"""v1 身份模型、会话及跨模块权限依赖。"""
import hashlib
import os
import secrets
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .database import connection
from .identity import hash_password

router = APIRouter(prefix="/auth", tags=["身份"])
bearer = HTTPBearer(auto_error=False)
TTL = 8 * 3600
Role = Literal["student", "publisher", "reviewer", "admin"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, Field(min_length=1, max_length=256)]
FIELDS = "u.id,u.username,u.display_name,u.role,u.org_id,u.enabled,u.account"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    username: Name
    password: Password


class Demo(Input):
    user_id: Name


class User(BaseModel):
    id: str
    username: str
    display_name: str
    role: Role
    org_id: str
    enabled: bool
    account: str | None = None


class Session(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int = TTL
    user: User


class Ack(BaseModel):
    ok: bool = True


class Page[T](BaseModel):
    items: list[T]
    page: int
    size: int
    total: int


def pagination(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    return page, size


def paginate(db, query, args, order, paging):
    page, size = paging
    total = db.execute(f"SELECT count(*) AS n FROM ({query}) t", args).fetchone()["n"]
    items = db.execute(f"{query} ORDER BY {order} LIMIT %s OFFSET %s",
                       (*args, size, (page-1)*size)).fetchall()
    return dict(items=items, page=page, size=size, total=total)


def audit(db, request, actor_id, action, target, result="ok"):
    db.execute("""INSERT INTO audit_logs(id,actor_id,action,target,result,request_id)
                  VALUES(%s,%s,%s,%s,%s,%s)""",
               (uuid4().hex, actor_id, action, target, result, request.state.request_id))


def demo_enabled():
    return os.getenv("DEMO_MODE", "").lower() in ("true", "1")


def require_demo():
    if not demo_enabled():
        raise HTTPException(404, "接口不存在")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(request: Request, credentials=Depends(bearer)):
    if not credentials:
        raise HTTPException(401, "请先登录")
    request.state.digest = digest(credentials.credentials)
    with connection() as db:
        row = db.execute(f"""SELECT {FIELDS} FROM auth_sessions s
            JOIN users u ON u.id=s.user_id JOIN orgs o ON o.id=u.org_id
            WHERE s.digest=%s AND s.expires_at>now() AND u.enabled AND o.enabled
            AND (NOT u.demo OR %s)""", (request.state.digest, demo_enabled())).fetchone()
    if not row:
        raise HTTPException(401, "登录已失效")
    return User(**row)


def require_role(*roles: Role):
    def check(user: User = Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "角色无操作权限")
        return user
    return check


def require_org(user, org_id):
    if user.org_id != org_id:
        raise HTTPException(403, "无该机构操作权限")


def issue(db, request, row):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM auth_sessions WHERE expires_at<=now()")
    db.execute("INSERT INTO auth_sessions VALUES(%s,%s,now()+%s * interval '1 second')",
               (digest(token), row["id"], TTL))
    audit(db, request, row["id"], "login", row["id"])
    return Session(access_token=token, user=User(**row))


@router.post("/login", response_model_exclude_none=True)
def login(body: Login, request: Request) -> Session:
    with connection() as db:
        row = db.execute(f"""SELECT {FIELDS},u.password_hash FROM users u JOIN orgs o ON o.id=u.org_id
            WHERE u.username=%s AND NOT u.demo AND u.enabled AND o.enabled FOR SHARE""",
                         (body.username,)).fetchone()
        stored = row["password_hash"] if row else "0"*32 + "$"
        if not secrets.compare_digest(hash_password(body.password, stored.split("$")[0]), stored):
            raise HTTPException(401, "账号或密码错误")
        return issue(db, request, row)


@router.get("/me", response_model_exclude_none=True)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.post("/logout")
def logout(request: Request, user: User = Depends(current_user)) -> Ack:
    with connection() as db:
        db.execute("DELETE FROM auth_sessions WHERE digest=%s", (request.state.digest,))
        audit(db, request, user.id, "logout", user.id)
    return Ack()


DEMO_QUERY = f"""SELECT {FIELDS} FROM users u JOIN orgs o ON o.id=u.org_id
                 WHERE u.demo AND u.enabled AND o.enabled"""


@router.get("/demo-accounts", dependencies=[Depends(require_demo)], response_model_exclude_none=True)
def demo_accounts(paging=Depends(pagination)) -> Page[User]:
    with connection(snapshot=True) as db:
        return paginate(db, DEMO_QUERY, (), "u.username", paging)


@router.post("/demo-login", dependencies=[Depends(require_demo)], response_model_exclude_none=True)
def demo_login(body: Demo, request: Request) -> Session:
    with connection() as db:
        row = db.execute(DEMO_QUERY + " AND u.id=%s FOR SHARE", (body.user_id,)).fetchone()
        if not row:
            raise HTTPException(404, "预设账号不存在")
        return issue(db, request, row)
