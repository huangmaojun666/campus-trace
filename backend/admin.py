"""机构、账号与管理统计。"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel

from .auth import (FIELDS, Input, Name, Page, Password, Role, User, audit, current_user,
                   demo_enabled, paginate, pagination, require_role)
from .database import connection
from .identity import hash_password

router = APIRouter(tags=["管理"])
admin = Depends(require_role("admin"))


class CreateUser(Input):
    username: Name
    display_name: Name
    password: Password
    role: Role
    org_id: Name
    account: Name | None = None


class EditUser(Input):
    role: Role | None = None
    org_id: Name | None = None
    enabled: bool | None = None
    display_name: Name | None = None
    account: Name | None = None


class NewOrg(Input):
    name: Name


class EditOrg(Input):
    name: Name | None = None
    enabled: bool | None = None


class Org(NewOrg):
    id: str
    enabled: bool


class Audit(BaseModel):
    id: str
    actor_id: str
    action: str
    target: str
    result: str
    request_id: str
    created_at: datetime


class Bucket(BaseModel):
    org_name: str
    count: int


class Point(BaseModel):
    date: str
    documents: int
    questions: int
    blocked: int


class Stats(BaseModel):
    documents: int
    chunks: int
    questions: int
    verified: int
    blocked: int
    checks: int
    by_org: list[Bucket]
    daily: list[Point]


def changes(body):
    values = body.model_dump(exclude_unset=True)
    if not values or any(v is None for v in values.values()):
        raise HTTPException(400, "请提供有效的修改字段")
    return values


def active_org(db, org_id):
    if not db.execute("SELECT 1 FROM orgs WHERE id=%s AND enabled FOR SHARE", (org_id,)).fetchone():
        raise HTTPException(404, "机构不存在或已停用")


@router.get("/users", response_model_exclude_none=True)
def users(q: str = "", role: Role | None = None, org_id: str | None = None,
          paging=Depends(pagination), actor=admin) -> Page[User]:
    query = f"""SELECT {FIELDS} FROM users u WHERE (NOT demo OR %s)
                AND (username ILIKE %s OR display_name ILIKE %s)
                AND role=coalesce(%s,role) AND org_id=coalesce(%s,org_id)"""
    with connection(snapshot=True) as db:
        return paginate(db, query, (demo_enabled(), f"%{q}%", f"%{q}%", role, org_id),
                        "u.username", paging)


@router.post("/users", response_model_exclude_none=True)
def create_user(body: CreateUser, request: Request, actor=admin) -> User:
    with connection() as db:
        if body.username == "admin":
            raise HTTPException(409, "admin 为初始化保留账号")
        active_org(db, body.org_id)
        row = db.execute(f"""INSERT INTO users AS u(id,username,display_name,password_hash,role,org_id,account)
            VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING {FIELDS}""",
            (uuid4().hex, body.username, body.display_name, hash_password(body.password),
             body.role, body.org_id, body.account)).fetchone()
        audit(db, request, actor.id, "user.create", row["id"])
        return row


@router.patch("/users/{user_id}", response_model_exclude_none=True)
def edit_user(user_id: str, body: EditUser, request: Request, actor=admin) -> User:
    fields = changes(body)
    if user_id == actor.id and (body.enabled is False or body.role not in (None,"admin")):
        raise HTTPException(409, "不能停用自己或移除自己的管理员权限")
    with connection() as db:
        if body.org_id:
            active_org(db, body.org_id)
        # 字段只来自禁止额外键的 EditUser 模型。
        assignments = ",".join(f"{key}=%s" for key in fields)
        row = db.execute(f"""UPDATE users AS u SET {assignments}
            WHERE id=%s AND NOT demo RETURNING {FIELDS}""", (*fields.values(), user_id)).fetchone()
        if not row:
            raise HTTPException(404, "未找到可编辑账号")
        db.execute("DELETE FROM auth_sessions WHERE user_id=%s", (user_id,))
        audit(db, request, actor.id, "user.update", user_id)
        return row


@router.get("/orgs")
def orgs(paging=Depends(pagination), actor=Depends(current_user)) -> Page[Org]:
    with connection(snapshot=True) as db:
        return paginate(db, "SELECT id,name,enabled FROM orgs WHERE enabled OR %s",
                        (actor.role == "admin",), "name", paging)


@router.post("/orgs")
def create_org(body: NewOrg, request: Request, actor=admin) -> Org:
    with connection() as db:
        row = db.execute("INSERT INTO orgs(id,name) VALUES(%s,%s) RETURNING id,name,enabled",
                         (uuid4().hex, body.name)).fetchone()
        audit(db, request, actor.id, "org.create", row["id"])
        return row


@router.patch("/orgs/{org_id}")
def edit_org(org_id: str, body: EditOrg, request: Request, actor=admin) -> Org:
    changes(body)
    if org_id == actor.org_id and body.enabled is False:
        raise HTTPException(409, "不能停用当前管理员所属机构")
    with connection() as db:
        row = db.execute("""UPDATE orgs SET name=coalesce(%s,name),enabled=coalesce(%s,enabled)
            WHERE id=%s RETURNING id,name,enabled""", (body.name, body.enabled, org_id)).fetchone()
        if not row:
            raise HTTPException(404, "机构不存在")
        if not row["enabled"]:
            db.execute("DELETE FROM auth_sessions WHERE user_id IN (SELECT id FROM users WHERE org_id=%s)",
                       (org_id,))
        audit(db, request, actor.id, "org.update", org_id)
        return row


@router.get("/audit-logs")
def logs(actor_id: str | None = None, action: str | None = None, target: str | None = None,
         since: AwareDatetime | None = None, until: AwareDatetime | None = None,
         paging=Depends(pagination), actor=admin) -> Page[Audit]:
    if since and until and since >= until:
        raise HTTPException(400, "开始时间必须早于结束时间")
    query = """SELECT * FROM audit_logs WHERE actor_id=coalesce(%s,actor_id)
        AND action=coalesce(%s,action) AND target=coalesce(%s,target)
        AND created_at>=coalesce(%s,'-infinity'::timestamptz)
        AND created_at<coalesce(%s,'infinity'::timestamptz)"""
    with connection(snapshot=True) as db:
        return paginate(db, query, (actor_id, action, target, since, until), "created_at DESC,id", paging)


@router.get("/dashboard")
def dashboard(days: int = Query(7, ge=1, le=366), actor=admin) -> Stats:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days-1)
    with connection(snapshot=True) as db:
        groups = db.execute("""WITH latest AS (
            SELECT DISTINCT ON (d.id) d.org_id,d.chunks FROM docs d JOIN registry r USING(id,v)
            ORDER BY d.id,(r.status='active') DESC,d.v DESC)
            SELECT o.name AS org_name,count(*) AS count,sum(json_array_length(l.chunks::json)) AS chunks
            FROM latest l JOIN orgs o ON o.id=l.org_id GROUP BY o.name ORDER BY o.name""").fetchall()
        metrics = db.execute("""SELECT (created_at AT TIME ZONE 'UTC')::date AS day,
            count(*) AS questions,sum(checks) AS checks,sum(verified) AS verified,sum(blocked) AS blocked
            FROM question_metrics WHERE created_at>=%s GROUP BY day""", (start,)).fetchall()
        docs = db.execute("""SELECT created::date AS day,count(DISTINCT id) AS n
            FROM docs WHERE created::date>=%s GROUP BY day""", (start.date(),)).fetchall()
    daily = {(start.date()+timedelta(days=i)): dict(documents=0, questions=0, blocked=0)
             for i in range(days)}
    for row in docs:
        if row["day"] in daily:
            daily[row["day"]]["documents"] = row["n"]
    for row in metrics:
        daily[row["day"]].update(questions=row["questions"], blocked=row["blocked"])
    return dict(documents=sum(g["count"] for g in groups), chunks=sum(g["chunks"] for g in groups),
                by_org=groups, daily=[dict(date=d.isoformat(), **v) for d,v in daily.items()],
                **{k: sum(r[k] for r in metrics) for k in ("questions","verified","blocked","checks")})
