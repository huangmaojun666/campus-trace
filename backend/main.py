import base64
import json
import os
from .database import connection, initialize
import uuid
from contextlib import contextmanager, asynccontextmanager
from pathlib import Path
from typing import Literal
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .knowledge import parse
from .ledger import LocalLedger
from .rag import inspect, retrieve, answer
from .schemas import Answer, DocumentList, Record, Version, errors

BASE = Path(__file__).resolve().parents[1]

@asynccontextmanager
async def lifespan(app):
    initialize(seed)
    yield

app = FastAPI(title="知源 · 校园制度问答", version="0.1", lifespan=lifespan)
if os.getenv("LEDGER_MODE","local") != "local":
    raise RuntimeError("尚未接入真实链，拒绝以本地模式代替")


def rows(db):
    return db.execute("SELECT * FROM docs ORDER BY seq DESC").fetchall()


def publish(db, ledger, title, org, raw, pdf=False, key=None):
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
    v = len(versions)+1
    db.execute("""INSERT INTO docs(id,v,title,org,author,raw,chunks)
                  VALUES(%s,%s,%s,%s,%s,%s,%s)""",(key,v,title,org,org+"发布员",raw,json.dumps(chunks,ensure_ascii=False)))
    ledger.register(db.execute("SELECT * FROM docs WHERE id=%s AND v=%s",(key,v)).fetchone())
    return key,v


def seed(db):
    ledger = LocalLedger(db)
    for title,org,body in json.loads((BASE/"data/samples.json").read_text(encoding="utf8")):
        key,v = publish(db,ledger,title,org,body.encode())
        ledger.review(key,v,"active","校级审核员")


@contextmanager
def session(write=False):
    with connection(snapshot=not write) as db:
        if write:
            # Serialize version changes while allowing concurrent readers.
            db.execute("LOCK TABLE docs IN SHARE ROW EXCLUSIVE MODE")
        yield db,LocalLedger(db)


class Upload(BaseModel):
    title: str = Field(min_length=1,max_length=80)
    org: Literal["教务处","学生处","计算机学院"]
    id: str | None = Field(None, description="新建省略，换版传原文档 id")
    content: str = Field(max_length=2800000, description="文件原始字节的 Base64")
    pdf: bool = False


class Review(BaseModel):
    action: Literal["active","rejected","revoked"]


class Question(BaseModel):
    question: str = Field(min_length=2,max_length=300, examples=["奖学金申请条件是什么？"])


@app.get("/api/documents", response_model=DocumentList, summary="列出全部文档版本与校验结果")
def documents():
    with session() as (db,ledger):
        return {"ledger":ledger.mode,"items":[{**inspect(r,ledger),"preview":"\n".join(json.loads(r["chunks"]))} for r in rows(db)]}


@app.post("/api/documents", response_model=Version, summary="新建文档或提交新版本",
          responses=errors({400:"文件、标题无效或已有待审版本",404:"原文档不存在"}))
def upload(data:Upload):
    with session(write=True) as (db,ledger):
        if data.id and not any(r["id"]==data.id for r in rows(db)):
            raise HTTPException(404,"原文档不存在")
        try:
            raw = base64.b64decode(data.content,validate=True)
            if not data.title.strip() or len(raw)>2*1024*1024:
                raise ValueError("请填写标题，文件上限 2 MiB")
            key,v = publish(db,ledger,data.title.strip(),data.org,raw,data.pdf,data.id)
            return {"id":key,"v":v}
        except ValueError as e:
            raise HTTPException(400,str(e))


@app.post("/api/documents/{key}/{v}/review", response_model=Record, summary="批准、驳回或废止指定版本",
          responses=errors({404:"未找到该版本",409:"校验失败或版本状态冲突"}))
def review(key:str,v:int,body:Review):
    with session(write=True) as (db,ledger):
        row = db.execute("SELECT * FROM docs WHERE id=%s AND v=%s",(key,v)).fetchone()
        if not row:
            raise HTTPException(404,"未找到该版本")
        if body.action=="active" and not inspect(row,ledger)["valid"]:
            raise HTTPException(409,"内容校验失败")
        try:
            ledger.review(key,v,body.action,"校级审核员")
        except ValueError as e:
            raise HTTPException(409,str(e))
        return inspect(row,ledger)


@app.post("/api/ask", response_model=Answer, summary="检索有效条文并返回回答与引用",
          responses=errors({502:"模型配置或调用异常"}))
def ask(data:Question):
    with session() as (db,ledger):
        hits = retrieve(rows(db),ledger,data.question)
    try:
        return answer(data.question,hits)
    except (KeyError,IndexError,ValueError,httpx.HTTPError):
        raise HTTPException(502,"请检查模型地址、密钥和模型名称")


if (BASE/"dist").is_dir():
    app.mount("/", StaticFiles(directory=BASE/"dist",html=True))
