import json
import os
from .database import connection, initialize, legacy_base
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from . import admin, auth, catalog, chain_api, chat, documents as document_api, experiments, verification, runtime

from .embeddings import EmbeddingUnavailable
from .retrieval import VerificationUnavailable
from .rag import ModelFailure
from fastapi.staticfiles import StaticFiles
from .knowledge import parse
from .ledger import session, LedgerUnavailable, MissingRecord, chain_ledger
from .checks import ISSUER_JOIN, verify_version
from .rag import retrieve
from .schemas import ApiError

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
    if request.url.path in ("/", "/index.html") or request.url.path.startswith("/api/") or response.status_code >= 400:
        response.headers["Cache-Control"] = "no-store"
    return response


def failure(request, status, message):
    codes = {400:"BAD_REQUEST", 401:"UNAUTHORIZED", 403:"FORBIDDEN", 404:"NOT_FOUND",
             409:"CONFLICT", 422:"VALIDATION_ERROR", 502:"MODEL_ERROR", 503:"SERVICE_UNAVAILABLE"}
    data = dict(code=codes.get(status, f"HTTP_{status}"), message=message,
                request_id=request.state.request_id)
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


if (BASE/"dist").is_dir():
    app.mount("/", StaticFiles(directory=BASE/"dist",html=True))
