"""V01–V03 核验、片段证明和事件历史。"""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel

from .auth import Page, User, current_user, paginate, pagination
from .checks import evaluate
from .ledger import session, read_chunks
from .proof import generate_proof, leaf, verify_proof

router = APIRouter(prefix="/documents", tags=["验证与溯源"])
Positive = Annotated[int, Path(ge=1, le=2147483647)]
Mode = Literal["local", "fisco"]


class Check(BaseModel):
    doc_id: str
    v: int
    ledger: Mode
    status: Literal["pending", "active", "rejected", "expired", "revoked"]
    eligible: bool
    file_ok: bool
    root_ok: bool
    metadata_ok: bool
    issuer_ok: bool
    approved: bool
    checked_at: datetime
    reasons: list[Literal["file_mismatch", "chunk_mismatch", "metadata_mismatch", "inactive",
                          "unapproved", "issuer_mismatch", "missing", "chain_unavailable"]]
    tx_hash: str | None = None


class Sibling(BaseModel):
    side: Literal["left", "right"]
    hash: str


class Proof(BaseModel):
    doc_id: str
    v: int
    chunk: int
    leaf: str
    path: list[Sibling]
    root: str
    proof_ok: bool


class Event(BaseModel):
    action: str
    actor: str
    occurred_at: datetime
    v: int
    ledger: Mode
    tx_hash: str | None = None
    block_number: int | None = None


def visible(db, doc_id, v, user):
    # 与 V03 共用可见版本范围，查询不到和无权查看统一返回 404。
    filters = ["d.id=%s"]
    args = [doc_id]
    if v is not None:
        filters.append("d.v=%s")
        args.append(v)
    if user.role == "student":
        filters.append("o.enabled AND r.status IN ('active','expired','revoked')")
    elif user.role != "admin":
        filters.append("d.org_id=%s")
        args.append(user.org_id)
    source = """ FROM docs d JOIN orgs o ON o.id=d.org_id
                JOIN registry r ON r.id=d.id AND r.v=d.v
                LEFT JOIN users pub ON pub.id=d.author_id"""
    # 兼容独立主分支及 4 号的知识库迁移。存在目录时必须核对文档归属与库状态。
    catalog = db.execute("SELECT to_regclass('knowledge_bases') IS NOT NULL AS ready").fetchone()
    fields = "d.*, o.enabled AS org_enabled, pub.account AS issuer_account"
    if catalog["ready"]:
        source += """ JOIN documents m ON m.id=d.id AND m.org_id=d.org_id
                      JOIN knowledge_bases k ON k.id=m.kb_id AND k.org_id=m.org_id"""
        fields += ", k.enabled AS kb_enabled"
        if user.role == "student":
            filters.append("k.enabled AND d.sync='confirmed'")
    return fields, source + " WHERE " + " AND ".join(filters), tuple(args)


def load_version(db, ledger, doc_id, v, user):
    fields, source, args = visible(db, doc_id, v, user)
    row = db.execute("SELECT " + fields + source, args).fetchone()
    if not row:
        raise HTTPException(404, "版本不存在或不可见")
    check, info = evaluate(row, ledger)
    if user.role == "student" and not check["eligible"]:
        raise HTTPException(404, "版本不存在或不可见")
    return row, check, info


@router.get("/{doc_id}/versions/{v}/verification", response_model_exclude_none=True,
            summary="V01 重验版本与发布身份")
def verification(doc_id: str, v: Positive, user: User = Depends(current_user)) -> Check:
    with session() as (db, ledger):
        return load_version(db, ledger, doc_id, v, user)[1]


@router.get("/{doc_id}/versions/{v}/chunks/{chunk}/proof", summary="V02 获取片段的 Merkle 证明")
def proof(doc_id: str, v: Positive, chunk: Positive, user: User = Depends(current_user)) -> Proof:
    with session() as (db, ledger):
        row, _, info = load_version(db, ledger, doc_id, v, user)
        chunks = read_chunks(row)
        if chunk > len(chunks):
            raise HTTPException(404, "片段不存在")
        text = chunks[chunk-1]
        path = generate_proof(chunks, chunk)
        expected = info["merkle"]
        return Proof(doc_id=doc_id, v=v, chunk=chunk, leaf=leaf(text).hex(), path=path,
                     root=expected, proof_ok=verify_proof(text, path, expected,
                                                         chunk=chunk, count=len(chunks)))


@router.get("/{doc_id}/events", response_model_exclude_none=True, summary="V03 查看版本时间线")
def events(doc_id: str, v: int | None = Query(None, ge=1, le=2147483647),
           paging=Depends(pagination), user: User = Depends(current_user)) -> Page[Event]:
    with session() as (db, ledger):
        _, source, args = visible(db, doc_id, v, user)
        if not db.execute("SELECT 1" + source + " LIMIT 1", args).fetchone():
            raise HTTPException(404, "版本不存在或不可见")
        query = """SELECT CASE e.state WHEN 'pending' THEN '登记' WHEN 'active' THEN '通过'
                   WHEN 'expired' THEN '已替换' WHEN 'revoked' THEN '废止' ELSE '驳回' END AS action,
                   CASE WHEN %s THEN CASE WHEN e.state='pending' THEN '发布员' ELSE '审核员' END
                        ELSE e.actor END AS actor, e.occurred_at, e.v, e.ledger, e.tx_hash, e.block_number
                   FROM version_events e JOIN (SELECT d.id,d.v """ + source + """) versions
                   ON versions.id=e.id AND versions.v=e.v WHERE e.ledger=%s"""
        return paginate(db, query, (user.role == "student", *args, ledger.kind),
                        "e.occurred_at DESC, e.seq DESC", paging)
