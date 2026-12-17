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
"""


@contextmanager
def connection(snapshot=False):
    with psycopg.connect(row_factory=dict_row, connect_timeout=6) as db:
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


def initialize():
    with connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(82272419)")
        db.execute(SCHEMA)
        if not db.execute("SELECT 1 FROM docs LIMIT 1").fetchone():
            if not os.environ.get("CAMPUS_TEST_SCHEMA") and LEGACY.is_file():
                import_legacy(db, LEGACY)
        initialize_identity(db)
