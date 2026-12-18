"""Q01–06。普通与 SSE 请求共用同一组权限、检索、校验和保存逻辑。"""
import asyncio
import json
import os
from datetime import datetime
from time import perf_counter
from typing import Annotated, Literal
from uuid import uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from . import rag
from .auth import Ack, Input, Page, User, current_user, paginate, pagination
from .database import connection
from .embeddings import chunks
from .retrieval import VerificationUnavailable, select, verify, versions
from .schemas import ApiError

router = APIRouter(tags=["问答与会话"])
ID = Annotated[str, StringConstraints(min_length=1, pattern=r"^[^\x00]+$")]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2,
                                              max_length=300, pattern=r"^[^\x00]+$")]


class Scope(Input):
    kb_ids: list[ID] = Field(min_length=1, json_schema_extra={"uniqueItems": True})

    @field_validator("kb_ids")
    @classmethod
    def validate_ids(cls, values):
        if len(set(values)) != len(values) or any(not v.strip() for v in values):
            raise ValueError("请勿提交空白或重复的知识库")
        return values


class NewChat(Scope):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]+$")]


class Chat(NewChat):
    id: str
    updated_at: datetime


class Ask(Scope):
    question: Question
    chat_id: ID | None = None

    @field_validator("chat_id")
    @classmethod
    def validate_chat(cls, value):
        if value is None:
            raise ValueError("不建会话请省略 chat_id")
        return value


class Source(BaseModel):
    doc_id: str
    v: int = Field(ge=1)
    chunk: int = Field(ge=1)
    title: str
    org_name: str
    text: str
    score: float
    verified: bool
    ledger: Literal["local", "fisco"]
    tx_hash: str | None = None


class Answer(BaseModel):
    answer_id: str
    mode: Literal["extract", "generated", "refused"]
    answer: str
    sources: list[Source]
    elapsed_ms: int


class Turn(BaseModel):
    question: str
    result: Answer
    created_at: datetime


def visible(db, user, ids):
    org = user.org_id if user.role in ("publisher", "reviewer") else None
    rows = db.execute("""SELECT k.id FROM knowledge_bases k JOIN orgs o ON o.id=k.org_id
        WHERE k.id=ANY(%s) AND k.enabled AND o.enabled AND k.org_id=coalesce(%s,k.org_id)""",
        (ids, org))
    return {r["id"] for r in rows}


def require_scope(db, user, ids):
    if visible(db, user, ids) != set(ids):
        raise HTTPException(404, "知识库不存在、已停用或不可见")


def owned(db, user, chat_id, ids=None):
    row = db.execute("SELECT kb_ids FROM chats WHERE id=%s AND owner_id=%s",
                     (chat_id, user.id)).fetchone()
    if not row:
        raise HTTPException(404, "会话不存在或不可见")
    if ids is not None and set(ids) != set(row["kb_ids"]):
        raise HTTPException(400, "会话知识库范围不一致")
    return row["kb_ids"]


@router.post("/chats", operation_id="Q01")
def create_chat(data: NewChat, user: User = Depends(current_user)) -> Chat:
    with connection(snapshot=True) as db:
        require_scope(db, user, data.kb_ids)
        return db.execute("""INSERT INTO chats(id,owner_id,title,kb_ids) VALUES (%s,%s,%s,%s)
            RETURNING id,title,kb_ids,updated_at""",
            (uuid4().hex, user.id, data.title, data.kb_ids)).fetchone()


@router.get("/chats", operation_id="Q02")
def list_chats(q: str = "", paging=Depends(pagination), user: User = Depends(current_user)) -> Page[Chat]:
    if "\x00" in q:
        raise HTTPException(422, "查询条件无效")
    with connection(snapshot=True) as db:
        return paginate(db, """SELECT id,title,kb_ids,updated_at FROM chats
            WHERE owner_id=%s AND strpos(lower(title),lower(%s))>0""",
            (user.id, q.strip()), "updated_at DESC,id", paging)


def current_sources(db, ids, results, verifier):
    """批量复核来源。历史快照不能授权重放已失效的原文。"""
    keys = {(s["doc_id"], s["v"]) for result in results for s in result["sources"]}
    if not keys:
        return {}
    rows = db.execute("""SELECT d.* FROM docs d JOIN documents m ON d.id=m.id
        JOIN unnest(%s::text[],%s::int[]) AS scope(id,v) ON (d.id,d.v)=(scope.id,scope.v)
        WHERE m.kb_id=ANY(%s) AND d.sync='confirmed'""",
        ([k[0] for k in keys], [k[1] for k in keys], list(ids)))
    current = {}
    ledger = os.getenv("LEDGER_MODE", "local")
    for row in rows.fetchall():
        if verify(db, row, ledger, verifier)["eligible"]:
            current[row["id"], row["v"]] = chunks(row)
    return current


def still_valid(current, result):
    for source in result["sources"]:
        parts = current.get((source["doc_id"], source["v"]), [])
        number = source["chunk"]
        if not 1 <= number <= len(parts) or parts[number-1] != source["text"]:
            return False
    return True


@router.get("/chats/{chat_id}/turns", operation_id="Q03", response_model_exclude_none=True)
def turns(chat_id: str, request: Request, paging=Depends(pagination),
          user: User = Depends(current_user)) -> Page[Turn]:
    with connection(snapshot=True) as db:
        ids = owned(db, user, chat_id)
        page = paginate(db, "SELECT question,result,created_at,seq FROM chat_turns WHERE chat_id=%s",
                        (chat_id,), "seq", paging)
        results = [turn["result"] for turn in page["items"]]
        current = current_sources(db, visible(db, user, ids), results, getattr(request.app.state, "verifier", None))
        for result in results:
            if not still_valid(current, result):
                result["answer"] = "历史引用已失效或不可见，请重新提问。"
                for source in result["sources"]:
                    source.update(text="", verified=False)
        return page


@router.delete("/chats/{chat_id}", operation_id="Q04")
def remove_chat(chat_id: str, user: User = Depends(current_user)) -> Ack:
    with connection() as db:
        if not db.execute("DELETE FROM chats WHERE id=%s AND owner_id=%s RETURNING id",
                          (chat_id, user.id)).fetchone():
            raise HTTPException(404, "会话不存在或不可见")
    return Ack()


def prepare(data, user, verifier):
    # 两个首问同时补建相同向量时，重复读事务可能被 PG 中止。只在调用生成前重试。
    for attempt in range(3):
        try:
            return _prepare(data, user, verifier)
        except psycopg.errors.SerializationFailure:
            if attempt == 2:
                raise HTTPException(503, "索引正在更新，请稍后重试")


def _prepare(data, user, verifier):
    ledger = os.getenv("LEDGER_MODE", "local")
    if ledger not in ("local", "fisco") or ledger == "fisco" and verifier is None:
        raise VerificationUnavailable
    with connection(snapshot=True) as db:
        history = []
        if data.chat_id:
            owned(db, user, data.chat_id, data.kb_ids)
            history = [r["question"] for r in db.execute("""SELECT question FROM chat_turns
                WHERE chat_id=%s ORDER BY seq DESC LIMIT 4""", (data.chat_id,))]
        require_scope(db, user, data.kb_ids)
        rows = versions(db, data.kb_ids)
        query, sources, metrics, _ = select(db, rows, data.question, history=history,
            group="chain" if ledger == "fisco" else "central", verifier=verifier)
        db.execute("""INSERT INTO question_metrics(checks,verified,blocked)
            VALUES(%(checks)s,%(verified)s,%(blocked)s)""", metrics)
        return query, sources


def recheck(data, user, result, verifier):
    with connection(snapshot=True) as db:
        require_scope(db, user, data.kb_ids)
        if data.chat_id:
            owned(db, user, data.chat_id, data.kb_ids)
        if not still_valid(current_sources(db, data.kb_ids, [result], verifier), result):
            raise HTTPException(409, "回答期间来源已变化，请重新提问")


def save(data, user, result):
    if not data.chat_id:
        return
    with connection() as db:
        if not db.execute("""UPDATE chats SET updated_at=clock_timestamp()
            WHERE id=%s AND owner_id=%s RETURNING id""", (data.chat_id, user.id)).fetchone():
            raise HTTPException(404, "会话不存在或不可见")
        db.execute("INSERT INTO chat_turns(chat_id,question,result) VALUES(%s,%s,%s)",
                   (data.chat_id, data.question, Jsonb(result)))


async def finish(data, user, query, sources, verifier, started):
    result = await rag.generate(query, sources)
    if sources:
        await run_in_threadpool(recheck, data, user, result, verifier)
    return dict(result, answer_id=uuid4().hex, elapsed_ms=round((perf_counter()-started)*1000))


@router.post("/ask", operation_id="Q05", response_model_exclude_none=True, responses={502: {"model": ApiError}})
async def ask(data: Ask, request: Request, user: User = Depends(current_user)) -> Answer:
    started = perf_counter()
    verifier = getattr(request.app.state, "verifier", None)
    query, sources = await run_in_threadpool(prepare, data, user, verifier)
    result = await finish(data, user, query, sources, verifier, started)
    await run_in_threadpool(save, data, user, result)
    return result


def event(name, value):
    return f"event: {name}\ndata: {json.dumps(value, ensure_ascii=False)}\n\n"


@router.post("/ask/stream", operation_id="Q06", response_class=StreamingResponse, responses={
    200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}},
    502: {"model": ApiError},
})
async def stream(data: Ask, request: Request, user: User = Depends(current_user)):
    started = perf_counter()
    verifier = getattr(request.app.state, "verifier", None)
    query, sources = await run_in_threadpool(prepare, data, user, verifier)

    async def events():
        # 整句核对数值与编号后再增量投递，失败不发送未核验的模型输出。
        task = asyncio.create_task(finish(data, user, query, sources, verifier, started))
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=0.15)
                if await request.is_disconnected():
                    return
            result = task.result()
            for offset in range(0, len(result["answer"]), 8):
                if await request.is_disconnected():
                    return
                yield event("delta", {"text": result["answer"][offset:offset+8]})
            if await request.is_disconnected():
                return
            await run_in_threadpool(save, data, user, result)
            yield event("done", result)
        except (rag.ModelFailure, VerificationUnavailable, psycopg.Error, HTTPException) as exc:
            code, message = "SERVICE_UNAVAILABLE", "核验或存储服务不可用"
            if isinstance(exc, rag.ModelFailure):
                code, message = "MODEL_ERROR", "模型调用或回答引用校验失败"
            if isinstance(exc, HTTPException):
                code, message = f"HTTP_{exc.status_code}", exc.detail
            yield event("error", dict(code=code, message=message, request_id=request.state.request_id))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})
