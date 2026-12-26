"""知识库及文档归属。版本和登记信息继续由 docs、registry 保存。"""
from uuid import uuid4
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StrictBool, model_validator

from .auth import (Ack, Input, Name, Page, User, active_org, audit, current_user,
                   paginate, pagination, require_org, require_role)
from .database import connection
from .ledger import commitment, chain_ledger, LocalLedger, MissingRecord
from .checks import ISSUER_JOIN, verify_version

router = APIRouter(prefix="/knowledge-bases", tags=["知识库"])


class NewKB(Input):
    name: Name
    category: Name
    org_id: Name


class EditKB(Input):
    name: Name | None = None
    category: Name | None = None
    enabled: StrictBool | None = None

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set or None in self.model_dump(exclude_unset=True).values():
            raise ValueError("至少提交一个非空字段")
        return self


class KB(BaseModel):
    id: str
    org_id: str
    name: str
    category: str
    enabled: bool
    document_count: int
    active_count: int | None = None
    chunk_count: int | None = None


def visible_bases(user, kb_id=None, q=None, category=None, org_id=None, enabled=None):
    clauses, args = ["TRUE"], []
    if user.role == "student":
        clauses.append("k.enabled AND o.enabled")
    elif user.role != "admin":
        clauses.append("k.org_id=%s")
        args.append(user.org_id)
    for key, value in (("id", kb_id), ("category", category), ("org_id", org_id), ("enabled", enabled)):
        if value is not None and value != "":
            clauses.append(f"k.{key}=%s")
            args.append(value)
    if q:
        clauses.append("strpos(lower(k.name), lower(%s))>0")
        args.append(q.strip())
    return ("""SELECT k.id,k.org_id,k.name,k.category,k.enabled,k.seq
               FROM knowledge_bases k JOIN orgs o ON o.id=k.org_id WHERE """
            + " AND ".join(clauses), args)


def verified(row):
    try:
        return commitment(row) == (row["file_hash"], row["merkle"], row["meta_hash"])
    except (ValueError, TypeError, IndexError, AttributeError):
        return False


def student_verified(db, row):
    if not verified(row):
        return False
    if os.getenv("LEDGER_MODE", "local") == "local":
        # 历史导入可能只有原始署名。新上传必须复核当前发布和审核身份。
        if row["filename"] is None and not row["author_id"]:
            return True
        return verify_version(row, LocalLedger(db))["eligible"]
    try:
        return verify_version(row, chain_ledger())["eligible"]
    except MissingRecord:
        return False


def add_counts(db, items, user, stats=False):
    counts = {k["id"]: 0 for k in items}
    if user.role == "student":
        # one_active 保证每文档最多命中一次。学生计数不能泄露待审或损坏的文档。
        for row in db.execute("""SELECT m.kb_id,d.*,pub.account AS issuer_account, k.enabled AS kb_enabled,
                                 r.file_hash,r.merkle,r.meta_hash
            FROM documents m JOIN docs d ON d.id=m.id JOIN registry r ON (r.id,r.v)=(d.id,d.v)
            JOIN knowledge_bases k ON k.id=m.kb_id
            """ + ISSUER_JOIN + """
            WHERE m.kb_id=ANY(%s) AND r.status='active' AND d.sync='confirmed'""", (list(counts),)):
            if student_verified(db, row):
                counts[row["kb_id"]] += 1
    else:
        for row in db.execute("""SELECT kb_id,count(*) AS n FROM documents
                                 WHERE kb_id=ANY(%s) GROUP BY kb_id""", (list(counts),)):
            counts[row["kb_id"]] = row["n"]
    if stats and user.role != "student":
        by_id = {item["id"]: item for item in items}
        for item in items:
            item.update(active_count=0, chunk_count=0)
        for row in db.execute("""SELECT m.kb_id,count(*) AS n,sum(json_array_length(d.chunks::json)) AS chunks
            FROM documents m JOIN docs d ON d.id=m.id JOIN registry r ON (r.id,r.v)=(d.id,d.v)
            WHERE m.kb_id=ANY(%s) AND r.status='active' AND d.sync='confirmed'
            GROUP BY m.kb_id""", (list(counts),)):
            by_id[row["kb_id"]].update(active_count=row["n"], chunk_count=row["chunks"])
    for item in items:
        item["document_count"] = counts[item["id"]]


def detail(db, user, kb_id):
    query, args = visible_bases(user, kb_id)
    row = db.execute(query, args).fetchone()
    if not row:
        raise HTTPException(404, "知识库不存在或不可见")
    add_counts(db, [row], user)
    return row


def owned_base(db, user, kb_id, *, write=False):
    lock = "FOR UPDATE" if write else "FOR SHARE"
    row = db.execute(f"SELECT * FROM knowledge_bases WHERE id=%s {lock}", (kb_id,)).fetchone()
    if not row:
        raise HTTPException(404, "知识库不存在")
    require_org(user, row["org_id"])
    active_org(db, user.org_id)
    if not write and not row["enabled"]:
        raise HTTPException(409, "知识库已停用")
    return row


@router.get("", response_model_exclude_none=True)
def list_bases(stats: bool = False, q: str = "", category: str = "", org_id: str = "", enabled: bool | None = None,
               paging=Depends(pagination), user: User = Depends(current_user)) -> Page[KB]:
    with connection(snapshot=True) as db:
        query, args = visible_bases(user, q=q, category=category, org_id=org_id, enabled=enabled)
        page = paginate(db, query, args, "k.seq DESC", paging)
        add_counts(db, page["items"], user, stats)
        return page


@router.post("", response_model_exclude_none=True)
def create_base(body: NewKB, request: Request, user: User = Depends(require_role("publisher", "admin"))) -> KB:
    require_org(user, body.org_id)
    with connection() as db:
        active_org(db, body.org_id)
        key = uuid4().hex
        db.execute("""INSERT INTO knowledge_bases(id,org_id,name,category) VALUES(%s,%s,%s,%s)""",
                   (key, body.org_id, body.name, body.category))
        audit(db, request, user.id, "kb.create", key)
        return detail(db, user, key)


@router.get("/{kb_id}", response_model_exclude_none=True)
def get_base(kb_id: str, user: User = Depends(current_user)) -> KB:
    with connection(snapshot=True) as db:
        return detail(db, user, kb_id)


@router.patch("/{kb_id}", response_model_exclude_none=True)
def edit_base(kb_id: str, body: EditKB, request: Request,
              user: User = Depends(require_role("publisher", "admin"))) -> KB:
    with connection() as db:
        owned_base(db, user, kb_id, write=True)
        db.execute("""UPDATE knowledge_bases SET name=coalesce(%s,name),
                      category=coalesce(%s,category), enabled=coalesce(%s,enabled) WHERE id=%s""",
                   (body.name, body.category, body.enabled, kb_id))
        audit(db, request, user.id, "kb.edit", kb_id)
        return detail(db, user, kb_id)


@router.delete("/{kb_id}")
def delete_base(kb_id: str, request: Request, user: User = Depends(require_role("admin"))) -> Ack:
    with connection() as db:
        owned_base(db, user, kb_id, write=True)
        if db.execute("SELECT 1 FROM documents WHERE kb_id=%s LIMIT 1", (kb_id,)).fetchone():
            raise HTTPException(409, "知识库仍有文档，无法删除")
        db.execute("DELETE FROM knowledge_bases WHERE id=%s", (kb_id,))
        audit(db, request, user.id, "kb.delete", kb_id)
        return Ack()
