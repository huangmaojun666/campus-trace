"""隔离数据集上的实验执行核心；不读写业务库文档。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import uuid
from contextlib import contextmanager
from time import perf_counter
from typing import Any, Callable, Iterable

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from backend import rag
from backend.database import CATALOG_SCHEMA, QA_SCHEMA, SCHEMA as BASE_SCHEMA, VECTOR_SCHEMA
from backend.embeddings import Encoder, sync_vectors
from backend.identity import SCHEMA as IDENTITY_SCHEMA, hash_password
from backend.knowledge import digest, parse, root
from experiments.chain_ledger import ChainExperimentLedger, ChainUnavailable
from backend.ledger import LocalLedger
from backend.retrieval import VerificationUnavailable, select, versions
from experiments.scoring import (
    GROUPS,
    SCENES, V1_SCENES, CASES_PATH,
    aggregate,
    as_bool,
    expected_text,
    judge,
    load_cases,
    paired_differences,
)

def dataset_cases(dataset_id):
    return load_cases(CASES_PATH.with_name("cases-v2.csv") if dataset_id == "campus-v2" else CASES_PATH)


DATASETS = {
    "campus-v2": {"title": "校园制度实验题库 v2", "source": "experiments/cases-v2.csv", "documents": 6, "cases": 48},
    "campus-v1": {
        "title": "校园制度实验题库 v1",
        "source": "experiments/cases.csv",
        "documents": 6,
        "cases": 36,
    }
}

ORG_NAME = "实验教务处"
AUTHOR_NAME = "实验发布员"
REVIEWER_NAME = "实验复核"
MODEL_NAME = "offline-extractive"
KB_ID = "experiment-kb"
SUPPORT_REASONS = {"weak", "subject", "attribute", "time"}


class ExperimentError(Exception):
    pass


class DatasetNotFound(ExperimentError):
    pass


class InvalidConfig(ExperimentError):
    pass


def normalize_config(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise InvalidConfig("实验配置必须是对象")
    normalized = {
        "dataset_id": config.get("dataset_id"),
        "scenes": list(config.get("scenes") or []),
        "groups": list(config.get("groups") or []),
        "repeats": config.get("repeats"),
        "top_k": config.get("top_k"),
        "seed": config.get("seed"),
        "warmup": config.get("warmup", 0),
        "timeout_ms": config.get("timeout_ms", 0),
    }
    validate_config(normalized)
    return normalized


def validate_config(config: dict[str, Any]) -> None:
    dataset_id = config.get("dataset_id")
    if not isinstance(dataset_id, str) or not dataset_id:
        raise InvalidConfig("dataset_id 不能为空")
    if dataset_id not in DATASETS:
        raise DatasetNotFound(f"实验数据集不存在或未登记: {dataset_id}")

    scenes = config.get("scenes")
    groups = config.get("groups")
    if not isinstance(scenes, list) or not scenes:
        raise InvalidConfig("scenes 至少选择一个场景")
    if not isinstance(groups, list) or not groups:
        raise InvalidConfig("groups 至少选择一个实验组")
    if len(set(scenes)) != len(scenes) or any(item not in (V1_SCENES if dataset_id == "campus-v1" else SCENES) for item in scenes):
        raise InvalidConfig("scenes 必须是不重复的合法场景")
    if len(set(groups)) != len(groups) or any(item not in GROUPS for item in groups):
        raise InvalidConfig("groups 必须是不重复的合法实验组")

    repeats = config.get("repeats")
    top_k = config.get("top_k")
    seed = config.get("seed")
    warmup = config.get("warmup", 0)
    timeout_ms = config.get("timeout_ms", 0)
    if not isinstance(repeats, int) or isinstance(repeats, bool) or not 1 <= repeats <= 10:
        raise InvalidConfig("repeats 必须是 1 到 10 的整数")
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= 10:
        raise InvalidConfig("top_k 必须是 1 到 10 的整数")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise InvalidConfig("seed 必须是整数")
    if not isinstance(warmup, int) or isinstance(warmup, bool) or not 0 <= warmup <= 10:
        raise InvalidConfig("warmup 必须是 0 到 10 的整数")
    if (not isinstance(timeout_ms, int) or isinstance(timeout_ms, bool)
            or not 0 <= timeout_ms <= 600000):
        raise InvalidConfig("timeout_ms 必须是 0 到 600000 的整数")


def select_cases(
    config: dict[str, Any],
    cases: Iterable[dict[str, Any]] | None = None,
    per_scene: int | None = None,
    case_ids: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    all_cases = list(cases if cases is not None else dataset_cases(config["dataset_id"]))
    wanted_scenes = set(config.get("scenes") or [])
    selected = [case for case in all_cases if case["scene"] in wanted_scenes]

    if case_ids:
        wanted_ids = set(case_ids)
        selected = [case for case in selected if case["case_id"] in wanted_ids]
    elif per_scene is not None:
        if per_scene < 1:
            raise InvalidConfig("per_scene 必须大于 0")
        limited: list[dict[str, Any]] = []
        for scene in SCENES:
            scene_cases = [case for case in selected if case["scene"] == scene]
            limited.extend(scene_cases[:per_scene])
        selected = limited

    if not selected:
        raise InvalidConfig("当前配置没有选中任何题目")
    return selected


def trial_total(config: dict[str, Any], cases: Iterable[dict[str, Any]] | None = None) -> int:
    normalized = normalize_config(config)
    selected = select_cases(normalized, cases)
    return len(selected) * len(normalized["groups"]) * int(normalized["repeats"])


@contextmanager
def _temporary_schema():
    name = "exp_" + uuid.uuid4().hex
    with psycopg.connect(autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
    try:
        yield name
    finally:
        with psycopg.connect(autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))


@contextmanager
def _work_connection(schema: str):
    db = psycopg.connect(row_factory=dict_row, connect_timeout=6)
    try:
        db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        db.execute(BASE_SCHEMA)
        db.execute(IDENTITY_SCHEMA)
        db.execute(CATALOG_SCHEMA)
        db.execute(QA_SCHEMA)
        db.execute("""CREATE TABLE IF NOT EXISTS ledger_binding(
            singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
            chain_id text NOT NULL, group_id text NOT NULL, contract text NOT NULL)""")
        if not db.execute("""SELECT 1 FROM pg_constraint WHERE conrelid='docs'::regclass
                             AND conname='docs_document_fk'""").fetchone():
            db.execute("""ALTER TABLE docs ADD CONSTRAINT docs_document_fk
                          FOREIGN KEY(id,org_id) REFERENCES documents(id,org_id)
                          DEFERRABLE INITIALLY DEFERRED""")
        if db.execute("SELECT 1 FROM pg_available_extensions WHERE name='vector'").fetchone():
            db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            db.execute(VECTOR_SCHEMA)
        elif os.getenv("EMBEDDING_BASE_URL"):
            raise RuntimeError("已启用中文向量检索，请先安装 pgvector")

        # 所有身份只存在于本次 exp_ 临时 schema；采用正式校验所需的角色和机构。
        db.execute("INSERT INTO orgs(id,name) VALUES('experiment-org',%s)", (ORG_NAME,))
        secret_hash = hash_password(secrets.token_urlsafe(32))
        for key, name, role in (("experiment-publisher", AUTHOR_NAME, "publisher"),
                                ("experiment-reviewer", REVIEWER_NAME, "reviewer")):
            db.execute("""INSERT INTO users(id,username,display_name,password_hash,role,org_id)
                          VALUES(%s,%s,%s,%s,%s,'experiment-org')""",
                       (key, name, name, secret_hash, role))
        db.execute("""INSERT INTO knowledge_bases(id,org_id,name,category)
                      VALUES(%s,'experiment-org','实验制度库','实验制度')
                      ON CONFLICT(id) DO NOTHING""", (KB_ID,))
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _review_active(db, ledger: LocalLedger, key: str, version: int) -> None:
    ledger.review(key, version, "active", REVIEWER_NAME)
    db.execute(
        """INSERT INTO reviews(doc_id,v,reviewer_id,action,comment)
           VALUES(%s,%s,'experiment-reviewer','approve','实验隔离审核')""",
        (key, version),
    )


def _seed_document(db, ledger: LocalLedger, title: str, raw: bytes, key: str) -> None:
    chunks = parse(raw)
    db.execute(
        """INSERT INTO documents(id,org_id,kb_id) VALUES(%s,'experiment-org',%s)
           ON CONFLICT(id) DO NOTHING""",
        (key, KB_ID),
    )
    db.execute(
        """INSERT INTO docs(id,v,title,org,author,raw,chunks,org_id,author_id)
           VALUES(%s,1,%s,%s,%s,%s,%s,'experiment-org','experiment-publisher')""",
        (key, title, ORG_NAME, AUTHOR_NAME, raw, json.dumps(chunks, ensure_ascii=False)),
    )
    row = db.execute("SELECT * FROM docs WHERE id=%s AND v=1", (key,)).fetchone()
    ledger.register(row)
    _review_active(db, ledger, key, 1)


def _publish_next(db, ledger: LocalLedger, title: str, raw: bytes, key: str) -> int:
    current = db.execute("SELECT max(v) AS v FROM docs WHERE id=%s", (key,)).fetchone()["v"] or 0
    version = int(current) + 1
    chunks = parse(raw)
    db.execute(
        """INSERT INTO docs(id,v,title,org,author,raw,chunks,org_id,author_id)
           VALUES(%s,%s,%s,%s,%s,%s,%s,'experiment-org','experiment-publisher')""",
        (key, version, title, ORG_NAME, AUTHOR_NAME, raw, json.dumps(chunks, ensure_ascii=False)),
    )
    row = db.execute("SELECT * FROM docs WHERE id=%s AND v=%s", (key, version)).fetchone()
    ledger.register(row)
    return version


def _reset_dataset(db) -> None:
    db.execute("SET CONSTRAINTS ALL IMMEDIATE")
    db.execute(
        """TRUNCATE docs, registry, documents, reviews, ledger_operations, version_events
           RESTART IDENTITY CASCADE"""
    )


def _seed_dataset(db, ledger: LocalLedger, cases: Iterable[dict[str, Any]]) -> None:
    seen: set[str] = set()
    for case in cases:
        key = case["doc_id"]
        if key in seen:
            continue
        seen.add(key)
        _seed_document(db, ledger, case["title"], case["v1_text"].encode("utf-8"), key)


def _apply_scene(db, ledger: LocalLedger, case: dict[str, Any]) -> None:
    scene = case["scene"]
    key = case["doc_id"]
    if scene in {"normal", "unknown"}:
        return
    if scene in {"pending", "version"}:
        version = _publish_next(db, ledger, case["title"], case["v2_text"].encode("utf-8"), key)
        if scene == "version":
            _review_active(db, ledger, key, version)
        return
    # Only the synthetic exp_* schema may contain inconsistent reference fixtures.
    if scene in {"file_trust", "chunk_trust"}:
        if not db.execute("SELECT current_schema() AS name").fetchone()["name"].startswith("exp_"):
            raise InvalidConfig("失信样本仅限隔离实验库")
        text = case["changed_text"]
        if scene == "file_trust":
            db.execute("UPDATE registry SET file_hash=%s WHERE id=%s AND v=1", (digest(text.encode()), key))
        else:
            db.execute("UPDATE registry SET merkle=%s WHERE id=%s AND v=1", (root([text]), key))
        scene = scene.removesuffix("_trust")
    if scene == "file":
        db.execute(
            "UPDATE docs SET raw=%s WHERE id=%s AND v=1",
            (case["changed_text"].encode("utf-8"), key),
        )
        return
    if scene == "chunk":
        db.execute(
            "UPDATE docs SET chunks=%s WHERE id=%s AND v=1",
            (json.dumps([case["changed_text"]], ensure_ascii=False), key),
        )
        return
    raise InvalidConfig(f"未知场景: {scene}")


def _prepare_dataset(
    db,
    ledger: LocalLedger,
    all_cases: list[dict[str, Any]],
    case: dict[str, Any],
    encoder: Encoder | None,
) -> None:
    if hasattr(ledger, "begin"):
        ledger.begin(db, case)
    _reset_dataset(db)
    _seed_dataset(db, ledger, all_cases)
    _apply_scene(db, ledger, case)
    if encoder is not None:
        # 向量预同步不计入单题检索耗时；检索阶段只读向量表。
        sync_vectors(db, versions(db, [KB_ID]), encoder)


def _rotated(items: list[str], shift: int) -> list[str]:
    if not items:
        return []
    shift = shift % len(items)
    return items[shift:] + items[:shift]


def _cited_hits(answer_text: str, hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    indexes: set[int] = set()
    for match in re.finditer(r"\[(\d+)\]", answer_text or ""):
        index = int(match.group(1))
        if 1 <= index <= len(hits):
            indexes.add(index)
    return [hits[index - 1] for index in sorted(indexes)]


def _citation(hit: dict[str, Any], group: str) -> dict[str, Any]:
    source = {
        "doc_id": hit.get("doc_id") or hit.get("id"),
        "v": int(hit["v"]),
        "chunk": int(hit["chunk"]),
        "title": hit["title"],
        "org_name": hit.get("org_name") or hit.get("org"),
        "text": hit["text"],
        "score": float(hit["score"]),
        "verified": bool(hit.get("verified")) if "verified" in hit else (
            group != "plain" and bool(hit.get("valid")) and hit.get("status") == "active"
        ),
        "ledger": hit.get("ledger", "local"),
    }
    if hit.get("tx_hash"):
        source["tx_hash"] = hit["tx_hash"]
    return source


def _bad_keys(case: dict[str, Any]) -> set[tuple[str, int, int]]:
    scene = case["scene"]
    key = case["doc_id"]
    if scene in {"file", "chunk", "version", "file_trust", "chunk_trust"}:
        return {(key, 1, 1)}
    if scene == "pending":
        return {(key, 2, 1)}
    return set()


async def _generate(query: str, context: list[dict[str, Any]], timeout_ms: int, settings=None) -> dict[str, Any]:
    coroutine = rag.generate(query, context, settings) if settings else rag.generate(query, context)
    if timeout_ms > 0:
        return await asyncio.wait_for(coroutine, timeout=timeout_ms / 1000)
    return await coroutine


def _evaluate(
    db,
    case: dict[str, Any],
    group: str,
    repeat: int,
    config: dict[str, Any],
    chain: ChainExperimentLedger | None = None, settings=None,
) -> dict[str, Any]:
    question = case["question"]
    started = perf_counter()
    details: dict[str, Any] = {
        "retrieved": [],
        "context": [],
        "checks": [],
        "verify_ms": 0.0,
        "ledger": "fisco" if group == "chain" else "local",
        "encoder": None,
    }
    result: dict[str, Any] = {"mode": "error", "answer": "", "sources": []}
    context: list[dict[str, Any]] = []
    error = ""
    timed_out = False
    try:
        verifier = None
        if group == "chain":
            if chain is None:
                raise ChainUnavailable("C 组需要真实联盟链账本，禁止回退本地账本。")
            from backend.main import verify_source

            ledger = chain.mapped_ledger
            verifier = lambda database, row: verify_source(database, row, ledger=ledger)
        query, context, _, details = select(
            db,
            versions(db, [KB_ID]),
            question,
            top_k=int(config["top_k"]),
            group=group,
            verifier=verifier,
            experiment=True,
        )
        result = asyncio.run(
            _generate(query, context, int(config.get("timeout_ms") or 0), settings)
        )
    except asyncio.TimeoutError:
        timed_out = True
        error = "TimeoutError: 生成超时"
    except VerificationUnavailable as exc:
        if group == "chain":
            raise ChainUnavailable(f"C 组链上核验失败，已中止实验: {exc}") from exc
        error = type(exc).__name__
    except rag.ModelFailure as exc:
        error = f"ModelFailure: {exc.reason}"
    except Exception as exc:  # noqa: BLE001 - 单题错误写入 CSV，不中断整批
        error = type(exc).__name__
    latency_ms = (perf_counter() - started) * 1000

    answer_text = str(result.get("answer") or "")
    source_hits = list(result.get("sources") or [])
    cited_hits = _cited_hits(answer_text, source_hits)
    citations = [_citation(hit, group) for hit in cited_hits]
    refused = result.get("mode") == "refused"
    judged = judge(case, answer_text, citations, refused)
    model = os.getenv("LLM_MODEL") or MODEL_NAME if os.getenv("LLM_API_KEY") else MODEL_NAME

    if settings:
        model = settings.model
    retrieved = details.get("retrieved") or []
    checked = {
        (hit["doc_id"], int(hit["v"]), int(hit["chunk"]))
        for hit in retrieved
        if hit.get("checked")
    }
    blocked = {
        (hit["doc_id"], int(hit["v"]), int(hit["chunk"]))
        for hit in retrieved
        if hit.get("checked") and hit.get("excluded") not in (None, ["top_k"])
    }
    bad = _bad_keys(case)
    retrieved_count = sum(
        1 for hit in retrieved
        if not (set(hit.get("excluded") or []) & SUPPORT_REASONS)
    )
    encoder = details.get("encoder")
    tx_hashes = [str(citation["tx_hash"]) for citation in citations if citation.get("tx_hash")]
    verify_ms = float(details.get("verify_ms") or 0.0)

    return {
        "case_id": case["case_id"],
        "scene": case["scene"],
        "group": group,
        "repeat": repeat,
        "seed": int(config["seed"]),
        "top_k": int(config["top_k"]),
        "model": model,
        "ledger": "fisco" if group == "chain" else "local",
        "expected_doc_id": case["expected_doc_id"],
        "expected_v": case["expected_v"],
        "expected_answer": case["expected_answer"],
        "must_refuse": as_bool(case["must_refuse"]),
        "retrieved": retrieved_count,
        "checked_bad": len(bad & checked),
        "detected_bad": len(bad & blocked),
        "context": "\n".join(str(item.get("text", "")) for item in context),
        "citations": citations,
        "invalid_citations": judged["invalid_citations"],
        "citation_count": judged["citation_count"],
        "answer": answer_text,
        "refused": judged["refused"],
        "correct": judged["correct"],
        "latency_ms": round(latency_ms, 3),
        "verify_ms": round(verify_ms, 3) if group in {"central", "chain"} else 0.0,
        "tx_hash": ",".join(tx_hashes),
        "request_id": uuid.uuid4().hex,
        "error": error,
        "mode": str(result.get("mode") or ""),
        "encoder": list(encoder) if encoder else [],
        "checks": details.get("checks") or [],
        "candidates": retrieved,
        "timeout": timed_out,
    }


def samples_from_rows(
    rows: Iterable[dict[str, Any]],
    cases: Iterable[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    case_map = {case["case_id"]: case for case in (cases or dataset_cases("campus-v2"))}
    samples: list[dict[str, Any]] = []
    for row in rows:
        case = case_map[row["case_id"]]
        samples.append(
            {
                "case_id": row["case_id"],
                "group": row["group"],
                "scene": row["scene"],
                "repeat": int(row["repeat"]),
                "answer": row["answer"],
                "expected": expected_text(case),
                "question": case["question"], "original": case["v1_text"],
                "changed": (case["v2_text"] if case["scene"] in {"pending", "version"} else
                            "" if case["scene"] in {"unknown", "normal"} else case["changed_text"]),
                **{key: row[key] for key in ("context", "checks", "correct", "error", "verify_ms",
                                             "checked_bad", "detected_bad", "invalid_citations")},
                "citations": row["citations"],
                "elapsed_ms": int(round(float(row["latency_ms"]))),
                "refused": bool(row["refused"]),
            }
        )
    return samples


def run_trial(
    config: dict[str, Any],
    *,
    cases: Iterable[dict[str, Any]] | None = None,
    per_scene: int | None = None,
    case_ids: Iterable[str] | None = None,
    settings=None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    normalized = normalize_config(config)
    chain = None
    if "chain" in normalized["groups"]:
        chain = ChainExperimentLedger(reviewer_name=REVIEWER_NAME)

    all_cases = list(cases if cases is not None else dataset_cases(config["dataset_id"]))
    selected = select_cases(normalized, all_cases, per_scene=per_scene, case_ids=case_ids)
    total = len(selected) * len(normalized["groups"]) * int(normalized["repeats"])
    rows: list[dict[str, Any]] = []
    warmup_completed = 0
    warmup_errors = 0

    def evaluate(db, case, group, repeat):
        if group == "chain":
            return _evaluate(db, case, group, repeat, normalized, chain=chain, settings=settings)
        return _evaluate(db, case, group, repeat, normalized, settings=settings)

    with _temporary_schema() as schema:
        with _work_connection(schema) as db:
            if chain is not None:
                chain.bind_identity(db)
                ledger = chain
            else:
                ledger = LocalLedger(db)
            encoder = Encoder.configured()
            warmup_count = int(normalized["warmup"])
            if warmup_count > 0:
                selected_ids = {case["case_id"] for case in selected}
                warmup_case = next(
                    (case for case in all_cases
                     if case["scene"] == "normal" and case["case_id"] in selected_ids),
                    None,
                ) or next(
                    (case for case in all_cases if case["scene"] == "normal"),
                    selected[0],
                )
                for _ in range(warmup_count):
                    _prepare_dataset(db, ledger, all_cases, warmup_case, encoder)
                    for group in normalized["groups"]:
                        warmup_row = evaluate(db, warmup_case, group, 0)
                        warmup_completed += 1
                        if str(warmup_row.get("error") or "").strip():
                            warmup_errors += 1
            for case in selected:
                _prepare_dataset(db, ledger, all_cases, case, encoder)
                for repeat in range(1, int(normalized["repeats"]) + 1):
                    shift = (int(normalized["seed"]) + repeat - 1) % len(normalized["groups"])
                    for group in _rotated(normalized["groups"], shift):
                        rows.append(evaluate(db, case, group, repeat))
                        if progress is not None:
                            progress(len(rows), total)

    order = {case["case_id"]: index for index, case in enumerate(selected)}
    group_order = {group: index for index, group in enumerate(normalized["groups"])}
    rows.sort(key=lambda row: (order[row["case_id"]], int(row["repeat"]), group_order[row["group"]]))

    metrics = aggregate(rows, normalized["scenes"], normalized["groups"])
    return {
        "rows": rows,
        "metrics": metrics,
        "samples": samples_from_rows(rows, all_cases),
        "total": total,
        "completed": len(rows),
        "config": normalized,
        "selected_case_ids": [case["case_id"] for case in selected],
        "warmup_completed": warmup_completed,
        "warmup_errors": warmup_errors,
        "paired": paired_differences(rows, ("normal",), normalized["groups"]),
        "chain": chain.info() if chain is not None else None,
    }
