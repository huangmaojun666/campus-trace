"""PostgreSQL 运行库。旧 Docker SQLite 卷只在首次初始化时只读访问。"""
from contextlib import contextmanager
from pathlib import Path
import os
import logging

import psycopg
from psycopg.rows import dict_row
from psycopg import sql
from .identity import initialize_identity

LEGACY = Path("/legacy/campus.db")
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
    seq BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
    id TEXT NOT NULL, v INTEGER NOT NULL CHECK(v>0),
    title TEXT NOT NULL, org TEXT NOT NULL, author TEXT NOT NULL,
    raw BYTEA NOT NULL, chunks TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT to_char(CURRENT_TIMESTAMP AT TIME ZONE 'UTC','YYYY-MM-DD HH24:MI:SS'),
    PRIMARY KEY(id,v)
);
CREATE TABLE IF NOT EXISTS registry(
    id TEXT NOT NULL, v INTEGER NOT NULL,
    file_hash TEXT NOT NULL, merkle TEXT NOT NULL, meta_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','pending','rejected','expired','revoked')),
    reviewer TEXT,
    PRIMARY KEY(id,v), FOREIGN KEY(id,v) REFERENCES docs(id,v)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active ON registry(id) WHERE status='active';
CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON registry(id) WHERE status='pending';
CREATE TABLE IF NOT EXISTS version_events(
    seq BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id TEXT NOT NULL, v INTEGER NOT NULL, actor TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','active','rejected','expired','revoked')),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    ledger TEXT NOT NULL DEFAULT 'local', tx_hash TEXT, block_number BIGINT, contract TEXT,
    CHECK ((ledger='local' AND tx_hash IS NULL AND block_number IS NULL AND contract IS NULL)
        OR (ledger='fisco' AND tx_hash IS NOT NULL AND block_number IS NOT NULL AND contract IS NOT NULL)),
    UNIQUE(id,v,state,ledger), FOREIGN KEY(id,v) REFERENCES registry(id,v) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS version_history ON version_events(id,ledger,occurred_at DESC,seq DESC);
-- 身份迁移会回填 org_id，触发延迟外键检查。先完成 docs 的列变更。
ALTER TABLE docs ADD COLUMN IF NOT EXISTS filename text;
ALTER TABLE docs ADD COLUMN IF NOT EXISTS media_type text;
ALTER TABLE docs ADD COLUMN IF NOT EXISTS sync text NOT NULL DEFAULT 'confirmed'
    CHECK(sync IN ('processing','confirmed','failed'));
ALTER TABLE docs ADD COLUMN IF NOT EXISTS tx_hash text;
"""


@contextmanager
def connection(snapshot=False):
    # v1 的会话、轮次与审计时间统一返回 UTC，不依赖数据库宿主机时区。
    with psycopg.connect(row_factory=dict_row, connect_timeout=6, options="-c timezone=UTC") as db:
        if snapshot:
            db.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        name = os.environ.get("CAMPUS_TEST_SCHEMA")
        if name:
            db.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(name)))
            if db.execute("SELECT current_schema() AS s").fetchone()["s"] != name:
                raise RuntimeError("测试空间未初始化")
        yield db


def import_legacy(db, path):
    """保留原登记摘要，不为已改变的内容重新生成摘要。"""
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as src:
        src.execute("BEGIN")
        if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("旧库一致性检查失败")
        count = 0
        for row in src.execute("SELECT id,v,title,org,author,raw,chunks,created FROM docs ORDER BY rowid"):
            db.execute("""INSERT INTO docs(id,v,title,org,author,raw,chunks,created)
                          VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""", row)
            count += 1
        for row in src.execute("SELECT id,v,file_hash,merkle,meta_hash,status,reviewer FROM registry"):
            db.execute("INSERT INTO registry VALUES(%s,%s,%s,%s,%s,%s,%s)", row)
        if db.execute("SELECT count(*) AS n FROM registry").fetchone()["n"] != count:
            raise RuntimeError("旧库文档与登记记录数量不符，取消迁移")
        logging.getLogger("uvicorn.error").info("已读取旧库 %d 个文档版本",count)


CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_bases(
    id text PRIMARY KEY, org_id text NOT NULL REFERENCES orgs(id),
    name text NOT NULL CHECK(trim(name)<>''), category text NOT NULL CHECK(trim(category)<>''),
    enabled boolean NOT NULL DEFAULT true, legacy boolean NOT NULL DEFAULT false,
    seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    UNIQUE(org_id,name), UNIQUE(id,org_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS legacy_per_org ON knowledge_bases(org_id) WHERE legacy;
CREATE TABLE IF NOT EXISTS documents(
    id text PRIMARY KEY, org_id text NOT NULL, kb_id text NOT NULL,
    UNIQUE(id,org_id), FOREIGN KEY(kb_id,org_id) REFERENCES knowledge_bases(id,org_id)
);
CREATE INDEX IF NOT EXISTS documents_kb ON documents(kb_id);
CREATE TABLE IF NOT EXISTS reviews(
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_id text NOT NULL, v integer NOT NULL, reviewer_id text NOT NULL REFERENCES users(id),
    action text NOT NULL CHECK(action IN ('approve','reject','revoke')),
    comment text NOT NULL, reviewed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(doc_id,v) REFERENCES docs(id,v)
);
CREATE INDEX IF NOT EXISTS reviews_version ON reviews(doc_id,v,seq DESC);
CREATE TABLE IF NOT EXISTS ledger_operations(
    id text PRIMARY KEY, doc_id text NOT NULL, v integer NOT NULL,
    action text NOT NULL CHECK(action IN ('register','approve','reject','revoke')),
    actor_id text NOT NULL REFERENCES users(id), account text, comment text NOT NULL,
    mode text NOT NULL CHECK(mode IN ('local','fisco')),
    sync text NOT NULL CHECK(sync IN ('processing','confirmed','failed')),
    attempted boolean NOT NULL DEFAULT false,
    tx_hash text, block_number bigint, contract_address text, events jsonb,
    reason text, created_at timestamptz NOT NULL DEFAULT now(), confirmed_at timestamptz,
    FOREIGN KEY(doc_id,v) REFERENCES docs(id,v)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_unresolved ON ledger_operations(doc_id) WHERE sync<>'confirmed';
CREATE UNIQUE INDEX IF NOT EXISTS one_receipt ON ledger_operations(tx_hash) WHERE tx_hash IS NOT NULL;
CREATE INDEX IF NOT EXISTS ledger_version ON ledger_operations(doc_id,v,created_at);
"""


def legacy_base(db, org_id):
    row = db.execute("SELECT id FROM knowledge_bases WHERE org_id=%s AND legacy", (org_id,)).fetchone()
    if row:
        return row["id"]
    # 同名的普通库不得被自动当作历史库。
    return db.execute("""INSERT INTO knowledge_bases(id,org_id,name,category,legacy)
        SELECT gen_random_uuid()::text,%s,
          CASE WHEN EXISTS(SELECT 1 FROM knowledge_bases WHERE org_id=%s AND name='历史制度库')
               THEN '历史制度库-' || gen_random_uuid()::text ELSE '历史制度库' END,'历史制度',true
        RETURNING id""", (org_id, org_id)).fetchone()["id"]


def initialize_catalog(db):
    db.execute(CATALOG_SCHEMA)
    conflict = db.execute("""SELECT id FROM docs GROUP BY id
        HAVING count(DISTINCT org_id)<>1 OR bool_or(org_id IS NULL) LIMIT 1""").fetchone()
    if conflict:
        raise RuntimeError(f"文档归属缺失或跨机构，取消迁移：{conflict['id']}")
    for row in db.execute("""SELECT DISTINCT d.org_id FROM docs d
                             LEFT JOIN documents m USING(id) WHERE m.id IS NULL""").fetchall():
        org = row["org_id"]
        db.execute("""INSERT INTO documents(id,org_id,kb_id)
                      SELECT DISTINCT id,org_id,%s FROM docs WHERE org_id=%s
                      ON CONFLICT(id) DO NOTHING""", (legacy_base(db, org), org))
    # 首次导入时先恢复版本，再由身份迁移回填 org_id，最后建立文档父记录。
    if not db.execute("""SELECT 1 FROM pg_constraint WHERE conrelid='docs'::regclass
                         AND conname='docs_document_fk'""").fetchone():
        db.execute("""ALTER TABLE docs ADD CONSTRAINT docs_document_fk
                      FOREIGN KEY(id,org_id) REFERENCES documents(id,org_id)
                      DEFERRABLE INITIALLY DEFERRED""")


def check_ledger_binding(db, *, startup=False):
    """一个 schema 只对应一个真实链部署，避免切换模式后误用镜像。"""
    mode = os.getenv("LEDGER_MODE", "local")
    binding = db.execute("SELECT * FROM ledger_binding").fetchone()
    if mode == "local" and not binding:
        return
    if mode == "fisco":
        target = (os.getenv("FISCO_CHAIN_ID", "chain0"), os.getenv("FISCO_GROUP_ID", "group0"),
                  os.environ["FISCO_CONTRACT"].lower())
        if binding and target == (binding["chain_id"], binding["group_id"], binding["contract"]):
            return
        if not binding and startup and not db.execute("SELECT 1 FROM docs LIMIT 1").fetchone():
            db.execute("INSERT INTO ledger_binding(chain_id,group_id,contract) VALUES(%s,%s,%s)", target)
            return
    raise RuntimeError("数据库与账本配置不匹配，请使用该合约独立的数据库或 schema")


QA_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(
    id text PRIMARY KEY, owner_id text NOT NULL REFERENCES users(id),
    title text NOT NULL, kb_ids text[] NOT NULL CHECK(cardinality(kb_ids)>0),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS chats_owner ON chats(owner_id,updated_at DESC,id);
CREATE TABLE IF NOT EXISTS chat_turns(
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chat_id text NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    question text NOT NULL, result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS turns_chat ON chat_turns(chat_id,seq);
"""

VECTOR_SCHEMA = """
CREATE TABLE IF NOT EXISTS chunk_vectors(
    doc_id text NOT NULL, v int NOT NULL, chunk int NOT NULL CHECK(chunk>0),
    model text NOT NULL, revision text NOT NULL, dim int NOT NULL,
    content_hash text NOT NULL, embedding public.vector NOT NULL,
    PRIMARY KEY(model,revision,dim,doc_id,v,chunk),
    FOREIGN KEY(doc_id,v) REFERENCES docs(id,v) ON DELETE CASCADE,
    CHECK(public.vector_dims(embedding)=dim)
);
"""


def initialize():
    with connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(82272419)")
        db.execute(SCHEMA)
        db.execute("""CREATE TABLE IF NOT EXISTS ledger_binding(
            singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
            chain_id text NOT NULL, group_id text NOT NULL, contract text NOT NULL)""")
        if not db.execute("SELECT 1 FROM docs LIMIT 1").fetchone():
            if not os.environ.get("CAMPUS_TEST_SCHEMA") and LEGACY.is_file():
                import_legacy(db, LEGACY)
        initialize_identity(db)
        initialize_catalog(db)
        check_ledger_binding(db, startup=True)
        db.execute(QA_SCHEMA)
        # 临时 schema 的 search_path 不含 public，共享扩展但不共享数据表。
        if db.execute("SELECT 1 FROM pg_available_extensions WHERE name='vector'").fetchone():
            db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            db.execute(VECTOR_SCHEMA)
        elif os.getenv("EMBEDDING_BASE_URL"):
            raise RuntimeError("已启用中文向量检索，请先安装 pgvector")
