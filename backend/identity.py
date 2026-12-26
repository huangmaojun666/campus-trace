"""身份表与首次启动数据，在数据库初始化锁内执行。"""
import hashlib
import os
import secrets

SCHEMA = """
CREATE TABLE IF NOT EXISTS orgs(
    id text PRIMARY KEY, name text UNIQUE NOT NULL, enabled boolean NOT NULL DEFAULT true
);
CREATE TABLE IF NOT EXISTS users(
    id text PRIMARY KEY, username text UNIQUE NOT NULL, display_name text NOT NULL,
    role text NOT NULL CHECK(role IN ('student','publisher','reviewer','admin')),
    org_id text NOT NULL REFERENCES orgs(id), enabled boolean NOT NULL DEFAULT true,
    account text UNIQUE, password_hash text NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions(
    digest text PRIMARY KEY, user_id text NOT NULL REFERENCES users(id), expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS session_expiry ON auth_sessions(expires_at);
CREATE TABLE IF NOT EXISTS audit_logs(
    id text PRIMARY KEY, actor_id text NOT NULL, action text NOT NULL, target text NOT NULL,
    result text NOT NULL, request_id text NOT NULL, created_at timestamptz DEFAULT now() NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_time ON audit_logs(created_at DESC);
CREATE TABLE IF NOT EXISTS question_metrics(
    created_at timestamptz DEFAULT now() NOT NULL,
    checks integer NOT NULL, verified integer NOT NULL, blocked integer NOT NULL
);
ALTER TABLE question_metrics ADD COLUMN IF NOT EXISTS outcome text;
ALTER TABLE question_metrics ADD COLUMN IF NOT EXISTS elapsed_ms integer;
ALTER TABLE question_metrics ADD COLUMN IF NOT EXISTS failure text;
ALTER TABLE question_metrics ADD COLUMN IF NOT EXISTS retrieval_ms integer;
ALTER TABLE question_metrics ADD COLUMN IF NOT EXISTS verification_ms integer;
ALTER TABLE question_metrics ADD COLUMN IF NOT EXISTS response_ms integer;
ALTER TABLE question_metrics ADD COLUMN IF NOT EXISTS refusal_reason text;
CREATE INDEX IF NOT EXISTS metrics_time ON question_metrics(created_at);
ALTER TABLE docs ADD COLUMN IF NOT EXISTS org_id text REFERENCES orgs(id);
ALTER TABLE docs ADD COLUMN IF NOT EXISTS author_id text REFERENCES users(id);
"""


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768,
                         r=8, p=3, maxmem=64*1024*1024)
    return salt + "$" + key.hex()


def initialize_identity(db):
    db.execute(SCHEMA)
    # 旧版无密码预置账号退出使用。历史署名、登记摘要与审计记录保持原样。
    if db.execute("""SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema()
                     AND table_name='users' AND column_name='demo'""").fetchone():
        db.execute("DELETE FROM auth_sessions WHERE user_id IN (SELECT id FROM users WHERE demo)")
        db.execute("UPDATE docs SET author_id=NULL WHERE author_id IN (SELECT id FROM users WHERE demo)")
        db.execute("DELETE FROM users WHERE demo")
        db.execute("ALTER TABLE users DROP COLUMN demo, ALTER COLUMN password_hash SET NOT NULL")
    for key, name in (("student-office","学生处"), ("academic","教务处"), ("cs","计算机学院")):
        db.execute("INSERT INTO orgs(id,name) VALUES(%s,%s) ON CONFLICT DO NOTHING", (key,name))
    # 保留已登记的机构名称与元数据哈希，后续授权只看稳定 ID。
    db.execute("""INSERT INTO orgs(id,name)
                  SELECT gen_random_uuid()::text,org FROM
                  (SELECT DISTINCT org FROM docs WHERE org_id IS NULL) legacy
                  ON CONFLICT DO NOTHING""")
    db.execute("UPDATE docs SET org_id=o.id FROM orgs o WHERE docs.org_id IS NULL AND docs.org=o.name")
    password = os.getenv("INITIAL_ADMIN_PASSWORD") or ""
    if len(password) > 256:
        raise RuntimeError("INITIAL_ADMIN_PASSWORD 最多 256 个字符")
    if password and not db.execute("SELECT 1 FROM users WHERE username='admin'").fetchone():
        db.execute("""INSERT INTO users(id,username,display_name,role,org_id,password_hash)
                      VALUES('admin','admin','系统管理员','admin','student-office',%s)""",
                   (hash_password(password),))
