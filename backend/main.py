import base64
import json
import os
from .database import connection, initialize, legacy_base
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
import httpx
import psycopg
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from . import admin, auth, catalog, chain_api, chat, documents as document_api, experiments, verification, runtime

from .embeddings import EmbeddingUnavailable
from .retrieval import VerificationUnavailable
from .rag import ModelFailure
from .auth import current_user, require_role, require_org, audit, User
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .knowledge import parse
from .ledger import session, LedgerUnavailable, MissingRecord, read_chunks, chain_ledger
from .checks import ISSUER_JOIN, evaluate, verify_version
from .rag import inspect, retrieve, answer
from .schemas import ApiError, Answer, DocumentList, Record, Version, errors

BASE = Path(__file__).resolve().parents[1]


def verify_source(db, row, ledger=None):
    """检索与历史引用使用相同的 V01 核验，数据库只提供候选和账号映射。"""
    try:
        result = verify_version(row, chain_ledger() if ledger is None else ledger)
    except MissingRecord:
        return dict(doc_id=row["id"], v=row["v"], ledger="fisco",
                    eligible=False, reasons=["missing"])
    except LedgerUnavailable as exc:
        raise VerificationUnavailable from exc
    # 只向学生提供已落库的审批交易，防止把登记或其他版本的哈希当作生效证明。
    if result["eligible"] and not db.execute("""
            SELECT 1 FROM ledger_operations l JOIN version_events e
              ON (e.id,e.v,e.tx_hash)=(l.doc_id,l.v,l.tx_hash)
            WHERE l.mode='fisco' AND l.action='approve' AND l.sync='confirmed'
              AND e.ledger='fisco' AND e.state='active' AND e.contract=l.contract_address
              AND (l.doc_id,l.v,l.tx_hash)=(%s,%s,%s)""",
            (row["id"], row["v"], row["tx_hash"])).fetchone():
        result.update(eligible=False, reasons=["missing_approval_receipt"])
    return result


@asynccontextmanager
async def lifespan(app):
    mode = os.getenv("LEDGER_MODE", "local")
    if mode == "fisco":
        chain_ledger().client.call("admin")
    elif mode != "local":
        raise RuntimeError("未知账本模式")
    initialize()
    if mode == "fisco":
        app.state.verifier = verify_source
    try:
        yield
    finally:
        if mode == "fisco":
            del app.state.verifier

app = FastAPI(title="知源 · 校园制度问答", version="0.2.0", lifespan=lifespan)


app.add_exception_handler(chain_api.ChainError, chain_api.chain_error)

for router in (auth.router, admin.router, catalog.router, document_api.router,
               chain_api.router, experiments.router, verification.router, chat.router, runtime.router):
    app.include_router(router, prefix="/api/v1", responses={
        status: {"model": ApiError} for status in (400, 401, 403, 404, 409, 422, 503)
    })


@app.middleware("http")
async def request_id(request: Request, call_next):
    request.state.request_id = uuid.uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def failure(request, status, message):
    codes = {400:"BAD_REQUEST", 401:"UNAUTHORIZED", 403:"FORBIDDEN", 404:"NOT_FOUND",
             409:"CONFLICT", 422:"VALIDATION_ERROR", 502:"MODEL_ERROR", 503:"SERVICE_UNAVAILABLE"}
    data = dict(code=codes.get(status, f"HTTP_{status}"), message=message,
                request_id=request.state.request_id)
    if not request.url.path.startswith("/api/v1/"):
        data["detail"] = message
    return JSONResponse(data, status_code=status)


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    return failure(request, exc.status_code, exc.detail)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return failure(request, 422, "请检查请求字段和格式")


@app.exception_handler(psycopg.errors.UniqueViolation)
async def conflict(request, exc):
    return failure(request, 409, "名称或账号已使用")


@app.exception_handler(psycopg.OperationalError)
async def unavailable(request, exc):
    return failure(request, 503, "数据库暂不可用")


@app.exception_handler(LedgerUnavailable)
async def ledger_unavailable(request, exc):
    return failure(request, 503, "账本暂不可用，无法核验")


@app.exception_handler(MissingRecord)
async def missing(request, exc):
    return failure(request, 404, "没有登记记录")


ROW_QUERY = """SELECT d.*, pub.account AS issuer_account, k.enabled AS kb_enabled, o.enabled AS org_enabled
               FROM docs d JOIN orgs o ON d.org_id=o.id
               JOIN documents m ON m.id=d.id JOIN knowledge_bases k ON k.id=m.kb_id
               """ + ISSUER_JOIN

@app.exception_handler(ModelFailure)
async def model_failed(request, exc):
    return failure(request, 502, "模型调用或回答引用校验失败")


@app.exception_handler(VerificationUnavailable)
@app.exception_handler(EmbeddingUnavailable)
async def dependency_failed(request, exc):
    return failure(request, 503, "核验或嵌入服务暂不可用")


def rows(db):
    return db.execute(ROW_QUERY + "ORDER BY d.seq DESC").fetchall()


def available_rows(db):
    return db.execute(ROW_QUERY + """WHERE o.enabled AND k.enabled AND d.sync='confirmed'
                                    ORDER BY d.seq DESC""").fetchall()


def publish(db, ledger, title, org, raw, pdf=False, key=None, author=None):
    key = key or uuid.uuid4().hex
    versions = [r for r in rows(db) if r["id"]==key]
    if versions:
        if any(ledger.read(key,r["v"])["status"]=="pending" for r in versions):
            raise ValueError("已有待审核版本")
        title,org = versions[0]["title"],versions[0]["org"]
    try:
        chunks = parse(raw,pdf)
    except Exception as exc:
        raise ValueError("解析失败，请使用 UTF-8 文本或文字型 PDF") from exc
    if versions:
        org_id = versions[0]["org_id"]
        kb_id = db.execute("SELECT kb_id FROM documents WHERE id=%s", (key,)).fetchone()["kb_id"]
    else:
        org_id = db.execute("SELECT id FROM orgs WHERE name=%s", (org,)).fetchone()["id"]
        kb_id = legacy_base(db, org_id)
        db.execute("INSERT INTO documents VALUES(%s,%s,%s)", (key,org_id,kb_id))
    if not db.execute("SELECT 1 FROM knowledge_bases WHERE id=%s AND enabled FOR SHARE", (kb_id,)).fetchone():
        raise HTTPException(409, "知识库已停用")
    v = max((r["v"] for r in versions), default=0)+1
    db.execute("""INSERT INTO docs(id,v,title,org,author,raw,chunks,org_id)
                  VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
               (key,v,title,org,author or org+"发布员",raw,json.dumps(chunks,ensure_ascii=False),org_id))
    ledger.register(db.execute("SELECT * FROM docs WHERE id=%s AND v=%s",(key,v)).fetchone())
    return key,v


class Upload(BaseModel):
    title: str = Field(min_length=1,max_length=80)
    org: str = Field(min_length=1, max_length=120)
    id: str | None = Field(None, description="新建省略，换版传原文档 id")
    content: str = Field(max_length=2800000, description="文件原始字节的 Base64")
    pdf: bool = False


class Review(BaseModel):
    action: Literal["active","rejected","revoked"]


class Question(BaseModel):
    question: str = Field(min_length=2,max_length=300, examples=["奖学金申请条件是什么？"])


@app.get("/api/documents", response_model=DocumentList, summary="列出全部文档版本与校验结果")
def documents(user: User = Depends(current_user)):
    with session() as (db,ledger):
        items = []
        for row in (available_rows(db) if user.role == "student" else rows(db)):
            if user.role in ("publisher","reviewer") and row["org_id"] != user.org_id:
                continue
            try:
                check, info = evaluate(row, ledger)
            except MissingRecord:
                continue
            if user.role == "student" and not check["eligible"]:
                continue
            items.append({**info, "preview":"\n".join(read_chunks(row))})
        return {"ledger":ledger.mode, "items":items}


@app.post("/api/documents", response_model=Version, summary="新建文档或提交新版本",
          responses=errors({400:"文件、标题无效或已有待审版本",404:"原文档不存在"}))
def upload(data: Upload, request: Request, user: User = Depends(require_role("publisher"))):
    with session(write=True) as (db,ledger):
        org = db.execute("SELECT name FROM orgs WHERE id=%s", (user.org_id,)).fetchone()
        if data.org != org["name"]:
            raise HTTPException(403, "仅可提交本机构文件")
        if data.id:
            old = db.execute("SELECT org_id,filename FROM docs WHERE id=%s ORDER BY v DESC LIMIT 1",
                             (data.id,)).fetchone()
            if not old:
                raise HTTPException(404,"原文档不存在")
            require_org(user, old["org_id"])
            if old["filename"]:
                raise HTTPException(409, "请通过 v1 接口提交新版")
        try:
            raw = base64.b64decode(data.content,validate=True)
            if not data.title.strip() or len(raw)>2*1024*1024:
                raise ValueError("请填写标题，文件上限 2 MiB")
            key,v = publish(db,ledger,data.title.strip(),data.org,raw,data.pdf,data.id,user.username)
            db.execute("UPDATE docs SET org_id=%s,author_id=%s WHERE id=%s AND v=%s",
                       (user.org_id,user.id,key,v))
            audit(db, request, user.id, "document.publish", f"{key}/{v}")
            return {"id":key,"v":v}
        except ValueError as e:
            raise HTTPException(400,str(e))


@app.post("/api/documents/{key}/{v}/review", response_model=Record, summary="批准、驳回或废止指定版本",
          responses=errors({404:"未找到该版本",409:"校验失败或版本状态冲突"}))
def review(key:str,v:int,body: Review, request: Request, user: User = Depends(require_role("reviewer"))):
    with session(write=True) as (db,ledger):
        row = db.execute("SELECT * FROM docs WHERE id=%s AND v=%s",(key,v)).fetchone()
        if not row:
            raise HTTPException(404,"未找到该版本")
        require_org(user, row["org_id"])
        if row["filename"]:
            raise HTTPException(409, "请通过 v1 接口审核")
        kb_id = db.execute("SELECT kb_id FROM documents WHERE id=%s", (key,)).fetchone()["kb_id"]
        catalog.owned_base(db, user, kb_id)
        if row["author_id"] == user.id:
            raise HTTPException(403, "禁止自审")
        if body.action=="active" and not inspect(row,ledger)["valid"]:
            raise HTTPException(409,"内容校验失败")
        try:
            ledger.review(key,v,body.action,user.username)
            audit(db, request, user.id, "document."+body.action, f"{key}/{v}")
        except ValueError as e:
            raise HTTPException(409,str(e))
        return inspect(row,ledger)


@app.post("/api/ask", response_model=Answer, summary="检索有效条文并返回回答与引用",
          responses=errors({502:"模型配置或调用异常"}))
def ask(data: Question, user: User = Depends(current_user)):
    with session() as (db,ledger):
        metrics = dict(checks=0, verified=0, blocked=0)
        hits = retrieve(available_rows(db),ledger,data.question,metrics=metrics)
        db.execute("""INSERT INTO question_metrics(checks,verified,blocked)
                      VALUES(%(checks)s,%(verified)s,%(blocked)s)""", metrics)
    try:
        return answer(data.question,hits)
    except (KeyError,IndexError,ValueError,httpx.HTTPError):
        raise HTTPException(502,"请检查模型地址、密钥和模型名称")


if (BASE/"dist").is_dir():
    app.mount("/", StaticFiles(directory=BASE/"dist",html=True))
