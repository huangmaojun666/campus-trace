"""为每次测试创建独立的 PostgreSQL schema。"""
from contextlib import contextmanager
from unittest.mock import patch
import os
import uuid
import psycopg
from psycopg import sql


@contextmanager
def isolated():
    name = 'test_' + uuid.uuid4().hex
    schema = sql.Identifier(name)
    with psycopg.connect(autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            with patch.dict(os.environ, CAMPUS_TEST_SCHEMA=name, DEMO_MODE="true", INITIAL_ADMIN_PASSWORD=""):
                yield
        finally:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


def demo(client, role):
    response = client.post("/api/v1/auth/demo-login", json={"user_id": "demo-" + role})
    response.raise_for_status()
    return {"Authorization": "Bearer " + response.json()["access_token"]}
