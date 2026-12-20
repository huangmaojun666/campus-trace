"""5 号交给 8 号的隔离实验入口。python -m experiments.member5 > traces.jsonl"""
import asyncio
import csv
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from backend import rag
from backend.embeddings import EmbeddingUnavailable, Encoder, sync_vectors
from backend.main import publish, session
from backend.retrieval import VerificationUnavailable, select, versions
from tests.isolation import isolated


def run_trial(db, kb_ids, question, *, group, top_k=3, seed=42, verifier=None, bad_keys=()):
    """bad_keys 为已知异常的 (doc_id,v,chunk) 集合。仅匹配本次真正检查的片段。"""
    schema = os.environ.get("CAMPUS_TEST_SCHEMA", "")
    if (not schema.startswith("test_") or
            db.execute("SELECT current_schema() AS name").fetchone()["name"] != schema):
        raise ValueError("实验只允许在隔离测试空间运行")
    if group not in ("plain", "central", "chain") or top_k < 1:
        raise ValueError("实验分组或 top_k 无效")
    trace = dict(group=group, top_k=top_k, seed=seed, request_id=uuid4().hex,
                 model=os.getenv("LLM_MODEL") if os.getenv("LLM_API_KEY") else "extract",
                 ledger="fisco" if group == "chain" else "local", error=None)
    start = perf_counter()
    try:
        if group == "chain" and verifier is None:
            raise VerificationUnavailable
        query, context, _, details = select(db, versions(db, kb_ids), question, top_k=top_k,
                                            group=group, verifier=verifier, experiment=True)
        trace.update(details)
        checked = {(h["doc_id"], h["v"], h["chunk"]) for h in details["retrieved"]
                   if h.get("checked")}
        blocked = {(h["doc_id"], h["v"], h["chunk"]) for h in details["retrieved"]
                   if h.get("checked") and h.get("excluded") not in (None, ["top_k"])}
        trace.update(checked_bad=len(set(bad_keys) & checked), detected_bad=len(set(bad_keys) & blocked))
        answer = asyncio.run(rag.generate(query, context))
        citations = answer["sources"]
        trace.update(answer=answer["answer"], mode=answer["mode"], refused=answer["mode"] == "refused",
                     citations=citations, citation_count=len(citations),
                     tx_hash=[c["tx_hash"] for c in citations if c.get("tx_hash")])
    except (VerificationUnavailable, EmbeddingUnavailable, rag.ModelFailure) as exc:
        trace["error"] = type(exc).__name__
    trace["latency_ms"] = round((perf_counter()-start)*1000, 3)
    return trace


def samples():
    """六个场景各取奖学金一题。每题恢复同一起点，两个组使用相同的候选和配置。"""
    with Path(__file__).with_name("cases.csv").open(encoding="utf-8-sig") as file:
        cases = [r for r in csv.DictReader(file) if r["case_id"].endswith("01")]
    with isolated(with_samples=False), session(write=True) as (db, ledger):
        first = cases[0]
        key, _ = publish(db, ledger, first["title"], "学生处", first["v1_text"].encode())
        ledger.review(key, 1, "active", "独立审核员")
        kb = db.execute("SELECT kb_id FROM documents WHERE id=%s", (key,)).fetchone()["kb_id"]
        encoder = Encoder.configured()
        if encoder:
            sync_vectors(db, versions(db, [kb]), encoder)
        for case in cases:
            with db.transaction(force_rollback=True):
                scene = case["scene"]
                if scene == "file":
                    db.execute("UPDATE docs SET raw=%s WHERE id=%s", (case["changed_text"].encode(), key))
                if scene == "chunk":
                    db.execute("UPDATE docs SET chunks=%s WHERE id=%s",
                               (json.dumps([case["changed_text"]]), key))
                if scene in ("pending", "version"):
                    publish(db, ledger, case["title"], "学生处", case["v2_text"].encode(), key=key)
                    if scene == "version":
                        ledger.review(key, 2, "active", "独立审核员")
                bad = [(key, 1, 1)] if scene in ("file", "chunk", "version") else []
                if scene == "pending":
                    bad = [(key, 2, 1)]
                if encoder:
                    sync_vectors(db, versions(db, [kb]), encoder)
                for group in ("plain", "central"):
                    trace = run_trial(db, [kb], case["question"], group=group, bad_keys=bad)
                    yield dict(trace, case_id=case["case_id"], scene=scene, repeat=1,
                               question=case["question"], doc_id=key, expected_v=case["expected_v"],
                               expected_answer=case["expected_answer"], must_refuse=case["must_refuse"]=="true")


def boundaries():
    """对比仅一个主题不同的问法，保留被过滤的高相似度候选。"""
    with isolated(), session() as (db, ledger):
        kb = db.execute("SELECT id FROM knowledge_bases WHERE org_id='cs'").fetchone()["id"]
        for question in ("实验室开放时间是什么？", "自习室开放时间是什么？",
                         "实验室允许携带饮料吗？", "实验场所的开放时段是几点？"):
            trace = run_trial(db, [kb], question, group="central")
            yield dict(trace, question=question)


if __name__ == "__main__":
    for sample in samples():
        print(json.dumps(sample, ensure_ascii=False))
