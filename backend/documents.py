"""v1 文档列表、版本与正文。"""
import json
from datetime import datetime, timezone
from difflib import SequenceMatcher
from itertools import zip_longest
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field

from .auth import Input, User, Page, audit, current_user, paginate, pagination, require_org, require_role
from .catalog import owned_base, verified, student_verified
from .checks import ISSUER_JOIN
from .database import connection
from .document_files import read_upload
from .knowledge import digest, similarity
from .retrieval import normalize, support
from .ledger import LocalLedger
from .ledger_sync import record_operation

router = APIRouter(prefix="/documents", tags=["文档"])
Status = Literal["pending", "active", "expired", "rejected", "revoked"]
manager = require_role("publisher", "reviewer", "admin")
publisher = require_role("publisher")


class DocumentVersion(BaseModel):
    doc_id: str
    v: int
    title: str
    kb_id: str
    org_id: str
    org_name: str
    author_id: str
    status: Status
    sync: Literal["confirmed", "processing", "failed"]
    file_hash: str
    merkle_root: str
    meta_hash: str
    created_at: datetime
    reviewer_id: str | None = None
    reviewed_at: datetime | None = None
    comment: str | None = None
    tx_hash: str | None = None


class Document(BaseModel):
    id: str
    kb_id: str
    title: str
    org_id: str
    latest_v: int
    active_v: int | None = None
    summary: list[DocumentVersion] | None = None
    suggestions: list[str] | None = None


class Decision(Input):
    action: Literal["approve", "reject", "revoke"]
    comment: str = Field(max_length=2000)


class Preview(BaseModel):
    version: DocumentVersion
    text: str
    chunk_count: int


JOINS = """ FROM docs d JOIN documents m ON d.id=m.id
    JOIN knowledge_bases k ON k.id=m.kb_id JOIN orgs o ON o.id=m.org_id
    JOIN registry r ON (r.id,r.v)=(d.id,d.v)
    """ + ISSUER_JOIN
WITH_REVIEW = JOINS + """LEFT JOIN LATERAL (
    SELECT reviewer_id,reviewed_at,comment FROM reviews WHERE doc_id=d.id AND v=d.v
    ORDER BY seq DESC LIMIT 1) last_review ON true """
REVIEW_FIELDS = ",last_review.reviewer_id,last_review.reviewed_at,last_review.comment"
FIELDS = """d.id,d.v,d.seq,d.org_id,d.title,d.org,d.author,d.author_id,d.created,d.sync,d.tx_hash,
            m.kb_id,k.enabled AS kb_enabled,o.enabled AS org_enabled,pub.account AS issuer_account,
            r.status,r.file_hash,r.merkle,r.meta_hash"""


def version(row, *, student=False):
    review = {} if student else {k:row.get(k) for k in ("reviewer_id","reviewed_at","comment")}
    return DocumentVersion(doc_id=row["id"], v=row["v"], title=row["title"], kb_id=row["kb_id"],
        org_id=row["org_id"], org_name=row["org"], author_id=row["author_id"] or "",
        status=row["status"], sync=row["sync"], tx_hash=row["tx_hash"], file_hash=row["file_hash"],
        merkle_root=row["merkle"], meta_hash=row["meta_hash"],
        created_at=datetime.fromisoformat(row["created"]).replace(tzinfo=timezone.utc), **review)


def lookup(db, user, doc_id, v):
    row = db.execute(f"SELECT {FIELDS}{REVIEW_FIELDS},d.raw,d.chunks,d.filename,d.media_type" + WITH_REVIEW
                     + "WHERE d.id=%s AND d.v=%s", (doc_id,v)).fetchone()
    if row:
        if user.role == "student":
            if (row["org_enabled"] and row["kb_enabled"] and row["status"] == "active"
                    and row["sync"] == "confirmed" and student_verified(db, row)):
                return row
        elif user.role == "admin" or row["org_id"] == user.org_id:
            return row
    raise HTTPException(404, "文档版本不存在或不可见")


def suggested(row):
    questions = []
    for text in json.loads(row["chunks"]):
        topic = next((word for word in ("奖学金", "图书馆", "宿舍", "请假", "实验室", "选课", "借阅")
                      if word in row["title"] or word in text), row["title"])
        for term, suffix in (("条件", "申请条件是什么？"), ("材料包括", "申请需要哪些材料？"),
                             ("交至", "申请材料交到哪里？"), ("截止", "申请何时截止？"),
                             ("开放时间", "开放时间是什么？"), ("排名", "申请成绩排名上限是多少？"),
                             ("熄灯", "何时熄灯？")):
            if term not in text:
                continue
            question = topic + suffix
            q = normalize(question)
            if question not in questions and not support(q, row["title"], text,
                    similarity(q, normalize(row["title"] + " " + text)), 0):
                questions.append(question)
                break
        if len(questions) == 3:
            break
    return questions


@router.post("/preview")
def inspect_upload(file: UploadFile, doc_id: str = Form(""), user: User = Depends(publisher)):
    _, _, raw, chunks = read_upload(file)
    with connection(snapshot=True) as db:
        duplicate = db.execute("""SELECT d.title,d.v FROM docs d JOIN registry r USING(id,v)
            WHERE d.org_id=%s AND r.file_hash=%s ORDER BY d.seq DESC LIMIT 1""",
            (user.org_id, digest(raw))).fetchone()
        base = db.execute("""SELECT d.v,d.chunks FROM docs d JOIN registry r USING(id,v)
            WHERE d.org_id=%s AND d.id=%s ORDER BY (r.status='active') DESC,d.v DESC LIMIT 1""",
            (user.org_id, doc_id)).fetchone() if doc_id else None
        if doc_id and not base:
            raise HTTPException(404, "文档不可见")
        return dict(chunks=chunks, digest=digest(raw), duplicate=duplicate,
                    base_v=base["v"] if base else None, previous=json.loads(base["chunks"]) if base else [])


@router.get("/publication-summary")
def publication_summary(user: User = Depends(publisher)):
    with connection(snapshot=True) as db:
        return db.execute("""WITH latest AS (
            SELECT DISTINCT ON (d.id) d.id,d.sync,r.status FROM docs d JOIN registry r USING(id,v)
            WHERE d.org_id=%s ORDER BY d.id,d.v DESC)
            SELECT count(*) FILTER(WHERE status='active' AND sync='confirmed') AS active,
                count(*) FILTER(WHERE status='pending' AND sync='confirmed') AS pending,
                count(*) FILTER(WHERE status='rejected' AND sync='confirmed') AS rejected,
                count(*) FILTER(WHERE sync='processing') AS processing,
                count(*) FILTER(WHERE sync='failed') AS failed,
                count(*) FILTER(WHERE status='revoked' AND sync='confirmed') AS revoked
            FROM latest""", (user.org_id,)).fetchone()


@router.get("/queue")
def review_queue(user: User = Depends(require_role("reviewer"))):
    with connection(snapshot=True) as db:
        return db.execute("""SELECT count(*) FILTER(WHERE r.status='pending') AS pending,
            count(*) FILTER(WHERE d.sync='failed') AS failed,
            (SELECT count(*) FROM reviews WHERE reviewer_id=%s AND reviewed_at >=
             date_trunc('day',now(),'Asia/Shanghai')) AS today,
            count(*) FILTER(WHERE r.status='rejected') AS rejected
            FROM docs d JOIN registry r USING(id,v) WHERE d.org_id=%s""",
            (user.id, user.org_id)).fetchone()


@router.get("", response_model_exclude_none=True)
def list_documents(summary: bool = False, suggest: bool = False, kb_id: str = "", q: str = "", org_id: str = "", status: Status | None = None,
                   paging=Depends(pagination), user: User = Depends(current_user)) -> Page[Document]:
    clauses, args = ["TRUE"], []
    if user.role in ("publisher", "reviewer"):
        clauses.append("m.org_id=%s")
        args.append(user.org_id)
    if org_id:
        clauses.append("m.org_id=%s")
        args.append(org_id)
    if kb_id:
        clauses.append("m.kb_id=%s")
        args.append(kb_id)
    if q.strip():
        clauses.append("strpos(lower(d.title), lower(%s))>0")
        args.append(q.strip())
    where = " WHERE " + " AND ".join(clauses)
    with connection(snapshot=True) as db:
        if user.role == "student":
            page, size = paging
            result = dict(page=page, size=size, items=[], total=0)
            if status and status != "active":
                return result
            query = f"SELECT {FIELDS},d.raw,d.chunks,d.filename" + JOINS + where + """
                AND k.enabled AND o.enabled AND r.status='active' AND d.sync='confirmed' ORDER BY d.seq DESC"""
            # 先验证再分页，避免泄露无权查看的版本号及总数。
            with db.cursor(name="student_docs") as cursor:
                cursor.execute(query, args)
                for row in cursor:
                    if student_verified(db, row):
                        if (page-1)*size <= result["total"] < page*size:
                            result["items"].append(dict(row, latest_v=row["v"], active_v=row["v"], suggestions=suggested(row) if suggest else None))
                        result["total"] += 1
            return result
        query = """SELECT m.id,m.org_id,m.kb_id,(array_agg(d.title ORDER BY d.v DESC))[1] AS title,
            max(d.v) AS latest_v,max(d.v) FILTER (WHERE r.status='active') AS active_v,
            max(d.seq) AS last_seq""" + JOINS + where + " GROUP BY m.id"
        if status:
            query += " HAVING bool_or(r.status=%s)"
            args.append(status)
        result = paginate(db, query, args, "last_seq DESC", paging)
        if summary and result["items"]:
            by_id = {item["id"]: item for item in result["items"]}
            for item in by_id.values():
                item["summary"] = []
            rows = db.execute(f"SELECT {FIELDS}{REVIEW_FIELDS}" + WITH_REVIEW + """
                WHERE d.id=ANY(%s) AND (r.status IN ('pending','active') OR d.sync<>'confirmed'
                OR r.status=%s OR d.v=(SELECT max(x.v) FROM docs x WHERE x.id=d.id))
                ORDER BY d.v DESC""", (list(by_id), status or "")).fetchall()
            for row in rows:
                by_id[row["id"]]["summary"].append(version(row))
        return result


def publish(db, request, user, doc_id, kb_id, title, org, v, upload):
    filename, media, raw, chunks = upload
    row = db.execute("""INSERT INTO docs(id,v,title,org,author,raw,chunks,org_id,author_id,filename,media_type)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (doc_id,v,title,org,user.username,raw,json.dumps(chunks,ensure_ascii=False),
         user.org_id,user.id,filename,media)).fetchone()
    LocalLedger(db).register(row)
    sync = record_operation(db, row, user, "register")
    audit(db, request, user.id, "document.publish", f"{doc_id}/{v}", result=sync)
    return version(lookup(db, user, doc_id, v))


@router.post("", responses={413: {}, 415: {}}, response_model_exclude_none=True)
def create_document(request: Request, kb_id: Annotated[str, Form(min_length=1)],
                    title: Annotated[str, Form(min_length=1, max_length=80)], file: UploadFile,
                    user: User = Depends(publisher)) -> DocumentVersion:
    if not title.strip() or "\x00" in title:
        raise HTTPException(422, "请填写有效标题")
    upload = read_upload(file)
    with connection() as db:
        owned_base(db, user, kb_id)
        org = db.execute("SELECT name FROM orgs WHERE id=%s", (user.org_id,)).fetchone()["name"]
        doc_id = uuid4().hex
        db.execute("INSERT INTO documents(id,org_id,kb_id) VALUES(%s,%s,%s)", (doc_id,user.org_id,kb_id))
        return publish(db, request, user, doc_id, kb_id, title.strip(), org, 1, upload)


def lock_document(db, doc_id, user):
    doc = db.execute("SELECT * FROM documents WHERE id=%s FOR UPDATE", (doc_id,)).fetchone()
    if not doc:
        raise HTTPException(404, "文档不存在")
    require_org(user, doc["org_id"])
    owned_base(db, user, doc["kb_id"])
    if db.execute("SELECT 1 FROM ledger_operations WHERE doc_id=%s AND sync<>'confirmed'",
                  (doc_id,)).fetchone():
        raise HTTPException(409, "该文档有待对账操作")
    return doc


@router.post("/{doc_id}/versions", responses={413: {}, 415: {}}, response_model_exclude_none=True)
def revise(doc_id: str, request: Request, base_v: Annotated[int, Form(ge=1)], file: UploadFile,
           user: User = Depends(publisher)) -> DocumentVersion:
    upload = read_upload(file)
    with connection() as db:
        doc = lock_document(db, doc_id, user)
        latest = db.execute("SELECT title,org,v FROM docs WHERE id=%s ORDER BY v DESC LIMIT 1",
                            (doc_id,)).fetchone()
        if latest["v"] != base_v or db.execute(
                "SELECT 1 FROM registry WHERE id=%s AND status='pending'", (doc_id,)).fetchone():
            raise HTTPException(409, "已有待审稿或版本已更新，请刷新")
        return publish(db, request, user, doc_id, doc["kb_id"], latest["title"], latest["org"],
                       base_v+1, upload)


@router.get("/{doc_id}/versions", response_model_exclude_none=True)
def versions(doc_id: str, paging=Depends(pagination), user: User = Depends(manager)) -> Page[DocumentVersion]:
    with connection(snapshot=True) as db:
        query, args = f"SELECT {FIELDS}{REVIEW_FIELDS}" + WITH_REVIEW + " WHERE d.id=%s", [doc_id]
        if user.role != "admin":
            query += " AND d.org_id=%s"
            args.append(user.org_id)
        result = paginate(db, query, args, "d.v DESC", paging)
        if not result["total"]:
            raise HTTPException(404, "文档不存在或不可见")
        result["items"] = [version(row) for row in result["items"]]
        return result


@router.get("/{doc_id}/versions/{v}", response_model_exclude_none=True)
def preview(doc_id: str, v: int, user: User = Depends(current_user)) -> Preview:
    with connection(snapshot=True) as db:
        row = lookup(db, user, doc_id, v)
        chunks = json.loads(row["chunks"])
        return Preview(version=version(row, student=user.role=="student"),
                       text="\n".join(chunks), chunk_count=len(chunks))


@router.post("/{doc_id}/versions/{v}/review", response_model_exclude_none=True)
def review(doc_id: str, v: int, body: Decision, request: Request,
           user: User = Depends(require_role("reviewer"))) -> DocumentVersion:
    comment = body.comment.strip()
    if "\x00" in comment or (body.action != "approve" and not comment):
        raise HTTPException(422, "驳回或废止须填写有效理由")
    with connection() as db:
        lock_document(db, doc_id, user)
        row = lookup(db, user, doc_id, v)
        if row["author_id"] == user.id:
            raise HTTPException(403, "禁止自审")
        expected = "active" if body.action == "revoke" else "pending"
        if row["status"] != expected:
            raise HTTPException(409, "版本状态已变化，请刷新")
        if body.action == "approve" and not verified(row):
            raise HTTPException(409, "原件、分段或元数据校验失败")
        state = {"approve":"active", "reject":"rejected", "revoke":"revoked"}[body.action]
        sync = record_operation(db, row, user, body.action, comment)
        audit(db, request, user.id, "document."+state, f"{doc_id}/{v}", result=sync)
        return version(lookup(db, user, doc_id, v))


class Change(BaseModel):
    line: int
    before: str
    after: str


class Diff(BaseModel):
    from_v: int
    to_v: int
    changes: list[Change]


def lines(row):
    # 文本按原始换行比较，PDF / DOCX 按入库后的可引用段落比较。
    if row["media_type"] in ("text/plain","text/markdown"):
        return row["raw"].decode("utf-8-sig").splitlines()
    return json.loads(row["chunks"])


@router.get("/{doc_id}/diff")
def diff(doc_id: str, from_v: int = Query(ge=1), to_v: int = Query(ge=1),
         user: User = Depends(manager)) -> Diff:
    if from_v == to_v:
        raise HTTPException(400, "请选择两个不同版本")
    with connection(snapshot=True) as db:
        first = lookup(db, user, doc_id, from_v)
        second = lookup(db, user, doc_id, to_v)
        if not verified(first) or not verified(second):
            raise HTTPException(409, "版本校验失败")
        a, b = lines(first), lines(second)
    changes = []
    for tag, i, end, j, stop in SequenceMatcher(None,a,b).get_opcodes():
        if tag == "equal":
            continue
        for offset, (before, after) in enumerate(zip_longest(a[i:end], b[j:stop], fillvalue="")):
            changes.append(Change(line=(i if tag == "delete" else j)+offset+1, before=before, after=after))
    return Diff(from_v=from_v,to_v=to_v,changes=changes)


@router.get("/{doc_id}/versions/{v}/file", response_class=Response,
            responses={200: {"content": {"application/octet-stream": {"schema": {"type":"string","format":"binary"}}}}})
def download(doc_id: str, v: int, user: User = Depends(current_user)):
    with connection(snapshot=True) as db:
        row = lookup(db, user, doc_id, v)
        if not verified(row):
            raise HTTPException(409, "原件校验失败")
        media = row["media_type"]
        name = row["filename"]
        if not name:
            pdf = row["raw"].startswith(b"%PDF-")
            media = "application/pdf" if pdf else "text/plain"
            name = f"document-v{v}." + ("pdf" if pdf else "txt")
        return Response(content=row["raw"], media_type=media, headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name,safe=""),
            "X-Content-Type-Options":"nosniff",
        })
