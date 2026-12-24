"""只在 Registry 隔离实验环境提供真实四节点 HTTP 学生联调，退出回收测试 schema。"""
import asyncio
import json
import os
from pathlib import Path
import threading
from unittest.mock import patch

import uvicorn
from fastapi.testclient import TestClient

from backend import main
from backend.database import connection
from chain.registry.deploy import check_lab, deploy
from chain.registry.sync import run_once
from tests.isolation import isolated, sign_in


def serve():
    check_lab()
    data = deploy()
    # 先在 local 模式创建隔离身份，再交由正式 fisco lifespan 绑定新 schema。
    with patch.dict(os.environ, LEDGER_MODE="local", LLM_API_KEY="", EMBEDDING_BASE_URL=""), isolated(with_samples=False):
        with connection() as db:
            for role, info in data["roles"].items():
                db.execute("UPDATE users SET account=%s WHERE id=%s", (info["account"], role))
        with patch.dict(os.environ, LEDGER_MODE="fisco", FISCO_CONTRACT=data["contract"],
                        FISCO_REGISTRY_BLOCK=str(data["block"])):
            with TestClient(main.app) as client:
                response = client.post("/api/v1/knowledge-bases", headers=sign_in(client, "publisher"),
                                       json={"name": "6号联合验收库", "category": "学生服务", "org_id": "student-office"})
                response.raise_for_status()
                kb = response.json()
            Path("/evidence/student-fixture.json").write_text(json.dumps({
                "base_url": "http://127.0.0.1:" + os.getenv("STUDENT_CHECK_PORT", "18089"),
                "kb_id": kb["id"], "kb_name": kb["name"], "title": "6号联合验收奖学金办法",
                "ledger": "fisco", "answer_mode": "extract", "contract": data["contract"],
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            stop = threading.Event()
            certificate_dir = os.environ["FISCO_CERT_DIR"]

            def synchronize():
                while not stop.wait(1):
                    # 仅此隔离 fixture 消费该文件；用于浏览器验证链证书不可用与恢复。
                    os.environ["FISCO_CERT_DIR"] = "/lab/student-unavailable-certs" if Path("/evidence/student-unavailable.flag").exists() else certificate_dir
                    try:
                        results = run_once()
                        if results:
                            print("ledger queue:", json.dumps(results), flush=True)
                    except Exception as exc:
                        # 依赖不可用时保持待确认，不伪造成功；下一轮仅按正式队列规则回读。
                        print("ledger queue unavailable:", type(exc).__name__, flush=True)

            worker = threading.Thread(target=synchronize, name="student-ledger-queue")
            worker.start()
            try:
                print("Student fixture: FISCO four nodes / extract / loopback-only HTTP", flush=True)
                asyncio.run(uvicorn.Server(uvicorn.Config(main.app, host="0.0.0.0", port=8000,
                                                        log_level="warning")).serve())
            finally:
                stop.set()
                worker.join(timeout=40)
                if worker.is_alive():
                    raise RuntimeError("Ledger queue did not stop before schema cleanup")


if __name__ == "__main__":
    serve()
