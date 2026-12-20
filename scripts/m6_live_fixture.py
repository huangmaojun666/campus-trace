"""为 6/7 号联合验收启动临时 schema，进程结束后清理；不启用外部模型或真实链。"""
import argparse
import importlib.util
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18088)
    parser.add_argument("--state", default="runtime/m6-live-fixture.json")
    args = parser.parse_args()
    if importlib.util.find_spec("backend.chat") is None or importlib.util.find_spec("backend.verification") is None:
        raise SystemExit("需要先集成 4/5 号文档问答与 3 号核验分支；请按 docs/6号联调复核与剩余工作.md 操作。")
    os.environ.update(LEDGER_MODE="local", CHAIN_QUERY_MODE="local", LLM_API_KEY="", EMBEDDING_BASE_URL="")
    import uvicorn
    from fastapi.testclient import TestClient
    from backend import main as backend
    from tests.isolation import isolated, sign_in

    target = Path(args.state).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with isolated():
        with TestClient(backend.app) as client:
            headers = sign_in(client, "publisher")
            response = client.post("/api/v1/knowledge-bases", headers=headers,
                                   json={"name": "6号联合验收库", "category": "学生服务", "org_id": "student-office"})
            response.raise_for_status()
            kb = response.json()
        target.write_text(json.dumps({"base_url": f"http://127.0.0.1:{args.port}", "kb_id": kb["id"],
                                      "kb_name": kb["name"], "title": "6号联合验收奖学金办法",
                                      "ledger": "local", "answer_mode": "extract"},
                                     ensure_ascii=False, indent=2), encoding="utf-8")
        print("临时测试环境：本地账本、原文摘录；只使用 tests.isolation 提供的四角色测试账号。", flush=True)
        uvicorn.run(backend.app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
