"""运行 python -m tests.registry_sample 输出固定的 UTF-8 三段样例。"""
import json
from backend.fisco import document_id, STATES
from backend.knowledge import parse
from backend.ledger import commitment
from backend.proof import generate_proof, leaf


def sample():
    raw = "奖学金申请条件\n学年成绩排名专业前 10%。\n本学年无纪律处分。".encode()
    return dict(id="0123456789abcdef0123456789abcdef", v=1, raw=raw,
                title="奖学金评审办法", org="学生处", author="publisher",
                chunks=json.dumps(parse(raw), ensure_ascii=False), created="2026-12-16 00:00:00")


def vector():
    row = sample()
    chunks = json.loads(row["chunks"])
    file_hash, merkle, meta = commitment(row)
    return dict(doc_id=row["id"], id_bytes32=document_id(row["id"]).hex(), v=row["v"],
                raw_utf8=row["raw"].decode(), metadata_utf8=json.dumps(
                    [row[k] for k in ("title", "org", "author")], ensure_ascii=False),
                file_hash=file_hash, merkle=merkle, meta_hash=meta,
                states=dict(enumerate(STATES)),
                proofs=[dict(chunk=i, text=t, leaf=leaf(t).hex(), path=generate_proof(chunks, i))
                        for i, t in enumerate(chunks, 1)])


if __name__ == "__main__":
    print(json.dumps(vector(), ensure_ascii=False, indent=2))
