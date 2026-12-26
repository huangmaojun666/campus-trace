"""v1 身份模型、会话及跨模块权限依赖。"""
import hashlib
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


class Register(Input):
    """学生仅提交用户名和密码。display_name 由服务端使用规范化后的 username 生成；role 和 org_id 由服务端固定。"""
    username: Name
    password: Annotated[str, Field(min_length=8, max_length=256)]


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


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(request: Request, credentials=Depends(bearer)):
    if not credentials:
        raise HTTPException(401, "请先登录")
    request.state.digest = digest(credentials.credentials)
    with connection() as db:
        row = db.execute(f"""SELECT {FIELDS},s.expires_at FROM auth_sessions s
            JOIN users u ON u.id=s.user_id JOIN orgs o ON o.id=u.org_id
            WHERE s.digest=%s AND s.expires_at>now() AND u.enabled AND o.enabled""",
                         (request.state.digest,)).fetchone()
    if not row:
        raise HTTPException(401, "登录已失效")
    request.state.session_expiry = row.pop("expires_at").timestamp()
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


def active_org(db, org_id):
    if not db.execute("SELECT 1 FROM orgs WHERE id=%s AND enabled FOR SHARE", (org_id,)).fetchone():
        raise HTTPException(404, "机构不存在或已停用")


def insert_user(db, body, role: Role, org_id: str, account=None, *, display_name=None):
    if body.username.casefold() == "admin":
        raise HTTPException(409, "admin 为初始化保留账号")
    active_org(db, org_id)
    return db.execute(f"""INSERT INTO users AS u(id,username,display_name,password_hash,role,org_id,account)
        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING {FIELDS}""",
        (uuid4().hex, body.username, display_name if display_name is not None else body.display_name, hash_password(body.password),
         role, org_id, account)).fetchone()


@router.post("/register", response_model_exclude_none=True, summary="学生注册并登录")
def register(body: Register, request: Request) -> Session:
    with connection() as db:
        row = insert_user(db, body, "student", "student-office", display_name=body.username)
        audit(db, request, row["id"], "user.register", row["id"])
        return issue(db, request, row)


@router.post("/login", response_model_exclude_none=True)
def login(body: Login, request: Request) -> Session:
    with connection() as db:
        row = db.execute(f"""SELECT {FIELDS},u.password_hash FROM users u JOIN orgs o ON o.id=u.org_id
            WHERE u.username=%s AND u.enabled AND o.enabled FOR SHARE""",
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
    from .model_settings import forget
    forget(request.state.digest)
    return Ack()
