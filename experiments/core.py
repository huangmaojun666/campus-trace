"""隔离数据集上的实验执行核心；不读写业务库文档。"""
from __future__ import annotations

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

from backend.database import SCHEMA as BASE_SCHEMA
from backend.identity import SCHEMA as IDENTITY_SCHEMA, hash_password
from backend.knowledge import parse
from backend.ledger import LocalLedger
from backend.rag import answer, retrieve
from experiments.scoring import (
    GROUPS,
    SCENES,
    aggregate,
    as_bool,
    expected_text,
    judge,
    load_cases,
)

DATASETS = {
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


class ExperimentError(Exception):
    pass


class DatasetNotFound(ExperimentError):
    pass


class ChainUnavailable(ExperimentError):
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
    if len(set(scenes)) != len(scenes) or any(item not in SCENES for item in scenes):
        raise InvalidConfig("scenes 必须是不重复的合法场景")
    if len(set(groups)) != len(groups) or any(item not in GROUPS for item in groups):
        raise InvalidConfig("groups 必须是不重复的合法实验组")

    repeats = config.get("repeats")
    top_k = config.get("top_k")
    seed = config.get("seed")
    if not isinstance(repeats, int) or isinstance(repeats, bool) or not 1 <= repeats <= 10:
        raise InvalidConfig("repeats 必须是 1 到 10 的整数")
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= 10:
        raise InvalidConfig("top_k 必须是 1 到 10 的整数")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise InvalidConfig("seed 必须是整数")


def select_cases(
    config: dict[str, Any],
    cases: Iterable[dict[str, Any]] | None = None,
    per_scene: int | None = None,
    case_ids: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    all_cases = list(cases if cases is not None else load_cases())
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
        # 所有身份只存在于本次 exp_ 临时 schema；采用正式校验所需的角色和机构。
        db.execute("INSERT INTO orgs(id,name) VALUES('experiment-org',%s)", (ORG_NAME,))
        secret_hash = hash_password(secrets.token_urlsafe(32))
        for key, name, role in (("experiment-publisher", AUTHOR_NAME, "publisher"),
                                ("experiment-reviewer", REVIEWER_NAME, "reviewer")):
            db.execute("""INSERT INTO users(id,username,display_name,password_hash,role,org_id)
                          VALUES(%s,%s,%s,%s,%s,'experiment-org')""",
                       (key, name, name, secret_hash, role))
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _rows(db) -> list[dict[str, Any]]:
    return db.execute("SELECT * FROM docs ORDER BY seq DESC").fetchall()


def _seed_document(db, ledger: LocalLedger, title: str, raw: bytes, key: str) -> None:
    chunks = parse(raw)
    db.execute(
        """INSERT INTO docs(id,v,title,org,author,raw,chunks,org_id,author_id)
           VALUES(%s,1,%s,%s,%s,%s,%s,'experiment-org','experiment-publisher')""",
        (key, title, ORG_NAME, AUTHOR_NAME, raw, json.dumps(chunks, ensure_ascii=False)),
    )
    row = db.execute("SELECT * FROM docs WHERE id=%s AND v=1", (key,)).fetchone()
    ledger.register(row)
    ledger.review(key, 1, "active", REVIEWER_NAME)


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
    db.execute("TRUNCATE docs, registry RESTART IDENTITY CASCADE")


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
            ledger.review(key, version, "active", REVIEWER_NAME)
        return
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
    return {
        "doc_id": hit["id"],
        "v": int(hit["v"]),
        "chunk": int(hit["chunk"]),
        "title": hit["title"],
        "org_name": hit["org"],
        "text": hit["text"],
        "score": float(hit["score"]),
        "verified": group != "plain" and bool(hit.get("valid")) and hit.get("status") == "active",
        "ledger": "local",
    }


def _evaluate(
    ledger: LocalLedger,
    dataset_rows: list[dict[str, Any]],
    case: dict[str, Any],
    group: str,
    repeat: int,
    config: dict[str, Any],
) -> dict[str, Any]:
    question = case["question"]
    started = perf_counter()
    hits: list[dict[str, Any]] = []
    result: dict[str, Any] = {"mode": "错误", "answer": "", "sources": []}
    error = ""
    retrieve_ms = 0.0
    try:
        hits = retrieve(
            dataset_rows,
            ledger,
            question,
            trusted=group != "plain",
            top_k=int(config["top_k"]),
        )
        retrieve_ms = (perf_counter() - started) * 1000
        result = answer(question, hits)
    except Exception as exc:  # noqa: BLE001 - 单题错误写入 CSV，不中断整批
        error = f"{type(exc).__name__}: {exc}"
    latency_ms = (perf_counter() - started) * 1000

    answer_text = str(result.get("answer") or "")
    source_hits = list(result.get("sources") or [])
    cited_hits = _cited_hits(answer_text, source_hits)
    citations = [_citation(hit, group) for hit in cited_hits]
    refused = result.get("mode") == "拒答"
    judged = judge(case, answer_text, citations, refused)
    tampered = case["scene"] in {"file", "chunk"}
    checked_bad = int(tampered and group in {"central", "chain"})
    detected_bad = int(bool(checked_bad) and refused)
    model = os.getenv("LLM_MODEL") or MODEL_NAME if os.getenv("LLM_API_KEY") else MODEL_NAME

    return {
        "case_id": case["case_id"],
        "scene": case["scene"],
        "group": group,
        "repeat": repeat,
        "seed": int(config["seed"]),
        "top_k": int(config["top_k"]),
        "model": model,
        "ledger": "local",
        "expected_doc_id": case["expected_doc_id"],
        "expected_v": case["expected_v"],
        "expected_answer": case["expected_answer"],
        "must_refuse": as_bool(case["must_refuse"]),
        "retrieved": len(hits),
        "checked_bad": checked_bad,
        "detected_bad": detected_bad,
        "context": "\n".join(hit["text"] for hit in hits),
        "citations": citations,
        "invalid_citations": judged["invalid_citations"],
        "citation_count": judged["citation_count"],
        "answer": answer_text,
        "refused": judged["refused"],
        "correct": judged["correct"],
        "latency_ms": round(latency_ms, 3),
        "verify_ms": round(retrieve_ms, 3) if group == "central" else 0.0,
        "tx_hash": "",
        "request_id": uuid.uuid4().hex,
        "error": error,
    }


def samples_from_rows(
    rows: Iterable[dict[str, Any]],
    cases: Iterable[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    case_map = {case["case_id"]: case for case in (cases or load_cases())}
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
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    normalized = normalize_config(config)
    if "chain" in normalized["groups"]:
        raise ChainUnavailable(
            "C 组真实联盟链尚未接入；当前 v0 仅支持 plain/central，不能用本地模拟账本冒充 chain。"
        )

    all_cases = list(cases if cases is not None else load_cases())
    selected = select_cases(normalized, all_cases, per_scene=per_scene, case_ids=case_ids)
    total = len(selected) * len(normalized["groups"]) * int(normalized["repeats"])
    rows: list[dict[str, Any]] = []

    with _temporary_schema() as schema:
        with _work_connection(schema) as db:
            ledger = LocalLedger(db)
            for case in selected:
                _reset_dataset(db)
                _seed_dataset(db, ledger, all_cases)
                _apply_scene(db, ledger, case)
                dataset_rows = _rows(db)
                for repeat in range(1, int(normalized["repeats"]) + 1):
                    shift = (int(normalized["seed"]) + repeat - 1) % len(normalized["groups"])
                    for group in _rotated(normalized["groups"], shift):
                        rows.append(_evaluate(ledger, dataset_rows, case, group, repeat, normalized))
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
    }
