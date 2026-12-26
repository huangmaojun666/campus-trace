"""为每次测试创建独立的 PostgreSQL schema。"""
from contextlib import contextmanager
from tests.environment import environment
import os
import json
from backend import main, model_settings
import uuid
import psycopg
from psycopg import sql


@contextmanager
def isolated(*, with_samples=True):
    name = 'test_' + uuid.uuid4().hex
    schema = sql.Identifier(name)
    with psycopg.connect(autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            with environment(CAMPUS_TEST_SCHEMA=name, INITIAL_ADMIN_PASSWORD="first-login"):
                main.initialize()
                with main.session(write=True) as (db, ledger):
                    samples = json.loads((main.BASE/"data/samples.json").read_text(encoding="utf8")) if with_samples else []
                    for title, org, body in samples:
                        key, v = main.publish(db, ledger, title, org, body.encode())
                        ledger.review(key, v, "active", "校级审核员")
                    db.execute("UPDATE docs SET org_id=o.id FROM orgs o WHERE docs.org=o.name")
                    for role in ("student", "publisher", "reviewer"):
                        db.execute("""INSERT INTO users(id,username,display_name,role,org_id,password_hash)
                                      SELECT %s,%s,%s,%s,org_id,password_hash FROM users WHERE id='admin'""",
                                   (role,role,role,role))
                yield
        finally:
            model_settings.configure(None)
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


def sign_in(client, role):
    response = client.post("/api/v1/auth/login", json={"username": role, "password": "first-login"})
    response.raise_for_status()
    return {"Authorization": "Bearer " + response.json()["access_token"]}
