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
from pydantic import BaseModel, Field, PrivateAttr, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from . import rag, model_settings
from .auth import Ack, Input, Page, User, current_user, paginate, pagination
from .database import connection
from .embeddings import chunks, EmbeddingUnavailable
from .retrieval import model_enabled, SOURCE_QUERY, VerificationUnavailable, select, verify, versions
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
    turn_count: int = 0
    last_question: str | None = None
    last_mode: str | None = None
    id: str
    updated_at: datetime


class Ask(Scope):
    _model: model_settings.ModelSettings | None = PrivateAttr(default=None)
    question: Question
    chat_id: ID | None = None
    start_chat: bool = False
    progress: bool = False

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
    fallback: str | None = None
    chat_id: str | None = None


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
        return paginate(db, """SELECT id,title,kb_ids,updated_at,
            (SELECT count(*) FROM chat_turns WHERE chat_id=chats.id) AS turn_count,
            latest.question AS last_question,latest.last_mode
            FROM chats LEFT JOIN LATERAL (
                SELECT question,result->>'mode' AS last_mode FROM chat_turns
                WHERE chat_id=chats.id ORDER BY seq DESC LIMIT 1
            ) latest ON true
            WHERE owner_id=%s AND strpos(lower(title),lower(%s))>0""",
            (user.id, q.strip()), "updated_at DESC,id", paging)


def current_sources(db, ids, results, verifier):
    """批量复核来源。历史快照不能授权重放已失效的原文。"""
    keys = {(s["doc_id"], s["v"]) for result in results for s in result["sources"]}
    if not keys:
        return {}
    rows = db.execute(SOURCE_QUERY + """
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
        for turn in page["items"]:
            result = turn["result"]
            if not still_valid(current, result):
                result["answer"] = "历史引用已失效或不可见，请重新提问。"
                for source in result["sources"]:
                    source.update(text="", verified=False)
            elif result.get("fallback") and result["mode"] != "refused":
                # 旧版在模型失败后展示的候选片段没有经过语义判断。
                result.update(rag.refusal())
                result.pop("fallback", None)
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
        generative = data._model is not None or model_enabled()
        search_started = perf_counter()
        query, sources, metrics, trace = select(db, rows, data.question, history=history,
            personal_model=data._model is not None, top_k=8 if generative else 3,
            group="chain" if ledger == "fisco" else "central", verifier=verifier)
        metrics["verification_ms"] = round(trace["verify_ms"])
        metrics["retrieval_ms"] = max(0, round((perf_counter()-search_started)*1000) - metrics["verification_ms"])
        if not rows:
            metrics["refusal_reason"] = "no_documents"
        elif not sources:
            if metrics["blocked"] and not trace["retrieved"]:
                metrics["refusal_reason"] = "blocked_candidates"
            elif not trace["retrieved"]:
                metrics["refusal_reason"] = "no_hits"
            else:
                metrics["refusal_reason"] = "no_eligible_hits"
        else:
            metrics["refusal_reason"] = "insufficient_evidence"
        if generative and history:
            query = {"历史问题": list(reversed(history[:2])), "当前问题": query}
        return query, sources, metrics


def record(metrics, started, outcome, failure=None):
    with connection() as db:
        db.execute("""INSERT INTO question_metrics(checks,verified,blocked,outcome,elapsed_ms,failure,
            retrieval_ms,verification_ms,response_ms,refusal_reason)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (metrics["checks"], metrics["verified"], metrics["blocked"],
            outcome, round((perf_counter()-started)*1000), failure, metrics.get("retrieval_ms"),
            metrics.get("verification_ms"), metrics.get("response_ms"),
            metrics.get("refusal_reason") if outcome == "refused" and not failure else None))


async def begin(data, user, verifier, started):
    try:
        return await run_in_threadpool(prepare, data, user, verifier)
    except (VerificationUnavailable, EmbeddingUnavailable) as exc:
        await run_in_threadpool(record, dict(checks=0, verified=0, blocked=0), started, "failed",
                                "verification" if isinstance(exc, VerificationUnavailable) else "embedding")
        raise


def recheck(data, user, result, verifier):
    with connection(snapshot=True) as db:
        require_scope(db, user, data.kb_ids)
        if data.chat_id:
            owned(db, user, data.chat_id, data.kb_ids)
        if not still_valid(current_sources(db, data.kb_ids, [result], verifier), result):
            raise HTTPException(409, "回答期间来源已变化，请重新提问")


def save(data, user, result):
    if not data.chat_id and not data.start_chat:
        return
    with connection() as db:
        chat_id = data.chat_id
        if not chat_id:
            require_scope(db, user, data.kb_ids)
            chat_id = uuid4().hex
            db.execute("INSERT INTO chats(id,owner_id,title,kb_ids) VALUES (%s,%s,%s,%s)",
                       (chat_id, user.id, data.question[:40], data.kb_ids))
            result["chat_id"] = chat_id
        elif not db.execute("""UPDATE chats SET updated_at=clock_timestamp()
            WHERE id=%s AND owner_id=%s RETURNING id""", (data.chat_id, user.id)).fetchone():
            raise HTTPException(404, "会话不存在或不可见")
        db.execute("INSERT INTO chat_turns(chat_id,question,result) VALUES(%s,%s,%s)",
                   (chat_id, data.question, Jsonb(result)))


async def finish(data, user, query, sources, verifier, started, metrics):
    before = perf_counter()
    try:
        result = await rag.respond(query, sources, data._model)
    finally:
        metrics["response_ms"] = round((perf_counter()-before)*1000)
    if sources:
        before = perf_counter()
        try:
            await run_in_threadpool(recheck, data, user, result, verifier)
        finally:
            metrics["verification_ms"] += round((perf_counter()-before)*1000)
    return dict(result, answer_id=uuid4().hex, elapsed_ms=round((perf_counter()-started)*1000))


@router.post("/ask", operation_id="Q05", response_model_exclude_none=True, responses={502: {"model": ApiError}})
async def ask(data: Ask, request: Request, user: User = Depends(current_user)) -> Answer:
    started = perf_counter()
    verifier = getattr(request.app.state, "verifier", None)
    data._model = model_settings.current(request.state.digest)
    query, sources, metrics = await begin(data, user, verifier, started)
    try:
        result = await finish(data, user, query, sources, verifier, started, metrics)
        await run_in_threadpool(save, data, user, result)
    except Exception as exc:
        await run_in_threadpool(record, metrics, started, "failed", failure_reason(exc))
        raise
    await run_in_threadpool(record, metrics, started, result["mode"], result.get("fallback"))
    return result


def failure_reason(exc):
    if isinstance(exc, rag.ModelFailure):
        return exc.reason
    if isinstance(exc, VerificationUnavailable):
        return "verification"
    if isinstance(exc, HTTPException):
        return f"http_{exc.status_code}"
    return "internal"


def event(name, value):
    return f"event: {name}\ndata: {json.dumps(value, ensure_ascii=False)}\n\n"


@router.post("/ask/stream", operation_id="Q06", response_class=StreamingResponse, responses={
    200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}},
    502: {"model": ApiError},
})
async def stream(data: Ask, request: Request, user: User = Depends(current_user)):
    started = perf_counter()
    verifier = getattr(request.app.state, "verifier", None)
    data._model = model_settings.current(request.state.digest)
    query, sources, metrics = await begin(data, user, verifier, started)

    async def events():
        # 整句核对数值与编号后再增量投递，失败不发送未核验的模型输出。
        task = asyncio.create_task(finish(data, user, query, sources, verifier, started, metrics))
        outcome, failure = "cancelled", None
        try:
            if data.progress and not await request.is_disconnected():
                yield event("progress", {"verified": len(sources)})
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
            outcome, failure = result["mode"], result.get("fallback")
            yield event("done", result)
        except (rag.ModelFailure, VerificationUnavailable, psycopg.Error, HTTPException) as exc:
            outcome, failure = "failed", failure_reason(exc)
            code, message = "SERVICE_UNAVAILABLE", "核验或存储服务不可用"
            if isinstance(exc, rag.ModelFailure):
                code, message = "MODEL_ERROR", "模型调用或回答引用校验失败"
            if isinstance(exc, HTTPException):
                code, message = f"HTTP_{exc.status_code}", exc.detail
            yield event("error", dict(code=code, message=message, request_id=request.state.request_id))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await run_in_threadpool(record, metrics, started, outcome, failure)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})
