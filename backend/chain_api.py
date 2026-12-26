"""B01–B04 只读链浏览器，认证和分页复用 v1 公共依赖。"""
from datetime import datetime
import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .auth import Page, User, current_user, pagination, require_role
from .chain_client import ChainClient, ChainError, MissingReceipt
from .database import connection

router = APIRouter(prefix="/chain", tags=["联盟链"])


class Network(BaseModel):
    ledger: Literal["fisco"]
    chain_id: str
    group_id: str
    height: int
    contract: str
    nodes_online: int
    tx_count: int


class Node(BaseModel):
    id: str
    org_name: str
    online: bool
    height: int
    peers: list[str]


class BusinessEvent(BaseModel):
    doc_id: str
    v: int
    title: str
    org: str
    action: str
    tx_hash: str


class Block(BaseModel):
    business: list[BusinessEvent] = []
    number: int
    hash: str
    timestamp: datetime
    tx_hashes: list[str]


class ChainEvent(BaseModel):
    action: str
    actor: str
    occurred_at: datetime
    v: int
    ledger: Literal["fisco"]
    tx_hash: str | None = None
    block_number: int | None = None


class Tx(BaseModel):
    hash: str
    block_number: int
    contract: str
    actor: str
    success: bool
    events: list[ChainEvent]


class ChainDisabled(ChainError):
    pass


def chain_error(request: Request, exc: ChainError):
    if isinstance(exc, ChainDisabled):
        code, message = "CHAIN_DISABLED", "本地模式未启用真实链"
    else:
        code, message = "CHAIN_UNAVAILABLE", "联盟链暂不可用，无法核验"
    return JSONResponse(dict(code=code, message=message, request_id=request.state.request_id),
                        status_code=503)


def get_chain() -> ChainClient:
    # 单独启用只读查询不会切换文档账本。
    mode = os.getenv("CHAIN_QUERY_MODE", os.getenv("LEDGER_MODE", "local"))
    if mode == "local":
        raise ChainDisabled()
    if mode != "fisco":
        raise ChainError("未知查询模式")
    return ChainClient.configured()


@router.get("/overview", summary="B01 查询联盟链概览")
def overview(user: User = Depends(current_user), chain=Depends(get_chain)) -> Network:
    return chain.overview()


@router.get("/nodes", summary="B02 查询节点状态和连接关系")
def nodes(user: User = Depends(require_role("admin")), paging=Depends(pagination),
          chain=Depends(get_chain)) -> Page[Node]:
    page, size = paging
    rows = chain.topology()
    return dict(items=rows[(page-1)*size:page*size], total=len(rows), page=page, size=size)


@router.get("/blocks", summary="B03 按高度或倒序分页查询区块")
def blocks(number: int | None = Query(None, ge=0),
           user: User = Depends(require_role("publisher", "reviewer", "admin")),
           paging=Depends(pagination), chain=Depends(get_chain)) -> Page[Block]:
    result = chain.blocks(number, *paging)
    hashes = [h for block in result["items"] for h in block["tx_hashes"]]
    if hashes:
        with connection(snapshot=True) as db:
            rows = db.execute("""SELECT l.doc_id,l.v,l.action,l.tx_hash,l.block_number,d.title,d.org
                FROM ledger_operations l JOIN docs d ON d.id=l.doc_id AND d.v=l.v
                WHERE l.tx_hash=ANY(%s) AND l.sync='confirmed' AND l.mode='fisco'
                AND (%s OR d.org_id=%s)""", (hashes, user.role == "admin", user.org_id)).fetchall()
        for block in result["items"]:
            block["business"] = [row for row in rows if row["block_number"] == block["number"]
                                 and row["tx_hash"] in block["tx_hashes"]]
    return result


def student_visible(receipt):
    """与 3 号的 version_events 对账。未接入事件表时无法确认公开范围。"""
    with connection(snapshot=True) as db:
        schema = db.execute("""SELECT to_regclass('version_events') IS NOT NULL AS events,
                               to_regclass('knowledge_bases') IS NOT NULL AS catalog""").fetchone()
        if not schema["events"]:
            return False
        query = """SELECT e.v, e.actor, e.state FROM version_events e
                   JOIN docs d ON d.id=e.id AND d.v=e.v
                   JOIN orgs o ON o.id=d.org_id AND o.enabled
                   JOIN registry r ON r.id=d.id AND r.v=d.v
                   AND r.status IN ('active','expired','revoked')"""
        if schema["catalog"]:
            query += """ JOIN documents m ON m.id=d.id AND m.org_id=d.org_id
                         JOIN knowledge_bases k ON k.id=m.kb_id AND k.org_id=m.org_id
                         AND k.enabled AND d.sync='confirmed'"""
        query += """ WHERE e.ledger='fisco' AND e.tx_hash=%s AND e.block_number=%s
                     AND e.contract=%s ORDER BY e.seq"""
        rows = db.execute(query, (receipt["hash"], receipt["block_number"], receipt["contract"])).fetchall()
    actions = {"active": "通过", "expired": "已替换", "revoked": "废止"}
    return [(r["v"], r["actor"].lower(), actions.get(r["state"])) for r in rows] == [
        (e["v"], e["actor"], e["action"]) for e in receipt["events"]]


@router.get("/transactions/{tx_hash}", response_model_exclude_none=True,
            summary="B04 查询交易回执及 Registry 版本事件")
def transaction(tx_hash: str = Path(pattern=r"^0x[0-9a-fA-F]{64}$"),
                user: User = Depends(current_user), chain=Depends(get_chain)) -> Tx:
    try:
        receipt = chain.transaction(tx_hash)
    except MissingReceipt:
        raise HTTPException(404, "交易不存在或不可见") from None
    if user.role == "student":
        # 学生仅查看已公开版本的审核、替换和废止凭证，不泄露签名地址或待审信息。
        events = receipt["events"]
        if (not events or any(e["action"] not in ("通过", "已替换", "废止") for e in events)
                or not student_visible(receipt)):
            raise HTTPException(404, "交易不存在或不可见")
        receipt = dict(receipt, actor="审核员", events=[dict(e, actor="审核员") for e in events])
    return receipt
