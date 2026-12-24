"""机构、账号与管理统计。"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel

from .auth import (FIELDS, Input, Name, Page, Password, Role, User, audit, current_user,
                   active_org, insert_user, paginate, pagination, require_role)
from .database import connection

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
    quality: dict[str, int]
    by_org: list[Bucket]
    daily: list[Point]


def changes(body):
    values = body.model_dump(exclude_unset=True)
    if not values or any(v is None for v in values.values()):
        raise HTTPException(400, "请提供有效的修改字段")
    return values


@router.get("/users", response_model_exclude_none=True)
def users(q: str = "", role: Role | None = None, org_id: str | None = None,
          paging=Depends(pagination), actor=admin) -> Page[User]:
    query = f"""SELECT {FIELDS} FROM users u WHERE (username ILIKE %s OR display_name ILIKE %s)
                AND role=coalesce(%s,role) AND org_id=coalesce(%s,org_id)"""
    with connection(snapshot=True) as db:
        return paginate(db, query, (f"%{q}%", f"%{q}%", role, org_id),
                        "u.username", paging)


@router.post("/users", response_model_exclude_none=True)
def create_user(body: CreateUser, request: Request, actor=admin) -> User:
    with connection() as db:
        row = insert_user(db, body, body.role, body.org_id, body.account)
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
            WHERE id=%s RETURNING {FIELDS}""", (*fields.values(), user_id)).fetchone()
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
        quality = db.execute("""SELECT
            count(*) FILTER (WHERE outcome IN ('generated','extract')) AS answered,
            count(*) FILTER (WHERE outcome='refused') AS refused,
            count(*) FILTER (WHERE outcome='failed') AS failed,
            count(*) FILTER (WHERE outcome='cancelled') AS cancelled,
            count(*) FILTER (WHERE outcome='extract' AND failure IS NOT NULL) AS fallback,
            count(*) FILTER (WHERE failure='verification') AS verification_errors,
            count(*) FILTER (WHERE failure IN ('service','timeout','format','content','citation',
                'citation_index','configuration')) AS model_errors,
            coalesce(round(avg(elapsed_ms)),0)::int AS avg_ms,
            coalesce(percentile_disc(0.95) WITHIN GROUP (ORDER BY elapsed_ms),0) AS p95_ms,
            (SELECT count(*) FROM docs WHERE sync='failed') AS sync_failed,
            (SELECT count(*) FROM docs WHERE sync='processing') AS processing
            FROM question_metrics WHERE created_at>=%s""", (start,)).fetchone()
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
    return dict(quality=quality, documents=sum(g["count"] for g in groups), chunks=sum(g["chunks"] for g in groups),
                by_org=groups, daily=[dict(date=d.isoformat(), **v) for d,v in daily.items()],
                **{k: sum(r[k] for r in metrics) for k in ("questions","verified","blocked","checks")})

@router.get("/service-status")
def service_status(actor=admin):
    import os
    import httpx
    from .embeddings import Encoder, EmbeddingUnavailable
    with connection() as db:
        db.execute("SELECT 1")
    status = {"database": "正常", "embedding": "关键词检索", "model": "原文摘录"}
    try:
        encoder = Encoder.configured()
        if encoder:
            encoder.encode(["服务检查"])
            status["embedding"] = "向量编码正常"
    except EmbeddingUnavailable:
        status["embedding"] = "向量编码异常"
    if os.getenv("LLM_API_KEY"):
        status["model"] = "已配置，未探测"
        if os.getenv("LLM_BASE_URL") == "http://127.0.0.1:18085/v1":
            try:
                response = httpx.get("http://127.0.0.1:18085/openapi.json", timeout=3)
                response.raise_for_status()
                endpoint = "/v1/evidence" if os.getenv("LLM_MODEL") == "Qwen/Qwen3-Reranker-0.6B" else "/v1/chat/completions"
                status["model"] = "接口可达" if endpoint in response.json()["paths"] else "未发现模型接口"
            except (httpx.HTTPError, KeyError, ValueError):
                status["model"] = "接口异常"
    return status
