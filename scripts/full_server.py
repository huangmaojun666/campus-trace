"""Persistent single-machine demo. Only run inside the dedicated Compose project."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import uvicorn
from backend.database import connection, initialize
from backend.identity import hash_password
from chain.registry.deploy import deploy


def start():
    info = deploy()
    os.environ.update(FISCO_CONTRACT=info["contract"], FISCO_REGISTRY_BLOCK=str(info["block"]))
    # Separate roles and contract for the isolated C group. Never reuse business signers.
    try:
        lab = deploy("experiment")
        os.environ.update(EXPERIMENT_CONTRACT=lab["contract"], EXPERIMENT_BLOCK=str(lab["block"]))
    except Exception as exc:
        os.environ["EXPERIMENT_CONTRACT"] = "unavailable"
        print("Experiment ledger unavailable:", type(exc).__name__)
    credentials = Path("/evidence/accounts.json")
    if not credentials.exists():
        with credentials.open("x", encoding="utf-8") as out:
            json.dump({name: secrets.token_urlsafe(18) for name in
                       ("admin", "publisher", "reviewer", "student")}, out, indent=2)
    passwords = json.loads(credentials.read_text())
    os.environ["INITIAL_ADMIN_PASSWORD"] = passwords["admin"]
    initialize()
    with connection() as db:
        for role, name in [("publisher", "发布员"), ("reviewer", "审核员"), ("student", "学生")]:
            account = info["roles"].get(role, {}).get("account")
            db.execute("""INSERT INTO users(id,username,display_name,role,org_id,account,password_hash)
                          VALUES(%s,%s,%s,%s,'student-office',%s,%s) ON CONFLICT(id) DO NOTHING""",
                       (role, role, name, role, account, hash_password(passwords[role])))
    del os.environ["INITIAL_ADMIN_PASSWORD"]
    print("Registry", info["contract"], "block", info["block"])
    worker = subprocess.Popen([sys.executable, "-m", "chain.registry.sync", "--watch", "1"])
    try:
        uvicorn.run("backend.main:app", host="0.0.0.0", port=8000)
    finally:
        worker.terminate()
        worker.wait()


if __name__ == "__main__":
    start()
