"""导出 Q05 联调证据。运行前启动嵌入服务和生成服务，仅使用临时测试库。"""
import json
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import main
from backend.database import connection
from backend.embeddings import Encoder, sync_vectors
from backend.retrieval import versions
from tests.isolation import isolated, sign_in


def demo():
    with isolated(with_samples=False), TestClient(main.app) as client:
        headers = {role: sign_in(client, role) for role in ("publisher", "reviewer", "student")}

        def call(path, role="student", method="POST", expected=200, **kwargs):
            result = client.request(method, "/api/v1"+path, headers=headers[role], **kwargs)
            assert result.status_code == expected, (path, result.status_code, result.text[:300])
            return result.json()

        kb = call("/knowledge-bases", "publisher", json={
            "name": "奖助学金", "org_id": "student-office", "category": "学生事务"})["id"]
        raw = ("校级奖学金申请条件包括学年成绩排名位于专业前 10%，且本学年无纪律处分。\n"
               "奖学金申请材料包括申请表和成绩单。\n申请材料交至学生处。\n").encode()
        first = call("/documents", "publisher", data=dict(kb_id=kb, title="校级奖学金评审办法"),
                     files={"file": ("award-v1.txt", raw)})
        doc = first["doc_id"]
        path = f"/documents/{doc}/versions"
        result = {"kb_id": kb, "doc_id": doc, "ledger": "local", "index": [], "answers": []}
        encoder = Encoder.configured()
        result["embedding"] = encoder.key if encoder else None
        result["model"] = os.getenv("LLM_MODEL") if os.getenv("LLM_API_KEY") else None

        def build(force=False):
            if encoder:
                with connection() as db:
                    count = sync_vectors(db, versions(db, [kb]), encoder, force)
                    total = db.execute("SELECT count(*) AS n FROM chunk_vectors").fetchone()["n"]
                    result["index"].append(dict(written=count, total=total))

        def ask(label, question="奖学金申请成绩排名上限是多少？", expected=200, **extra):
            body = dict(kb_ids=[kb], question=question, **extra)
            value = call("/ask", json=body, expected=expected)
            result["answers"].append(dict(label=label, request=body, status=expected, response=value))
            for source in value.get("sources", []):
                preview = call(f"{path}/{source['v']}", method="GET")
                assert source["doc_id"] == doc and source["verified"]
                assert preview["text"].splitlines()[source["chunk"]-1] == source["text"]
            return value

        def approve(v):
            call(f"{path}/{v}/review", "reviewer", json={"action": "approve", "comment": "独立审核"})

        approve(1)
        build(force=True)
        build()
        with patch.dict(os.environ, LLM_API_KEY=""):
            assert ask("摘录")["mode"] == "extract"
        chat = call("/chats", json=dict(title="奖学金问答", kb_ids=[kb]))["id"]
        first_answer = ask("首版", chat_id=chat)
        assert "10%" in first_answer["answer"] and first_answer["sources"][0]["v"] == 1
        if os.getenv("LLM_API_KEY"):
            assert first_answer["mode"] == "generated"
        assert ask("段号定位", "申请材料交到哪里？")["sources"][0]["chunk"] == 3
        assert ask("无依据", "奖学金申请截止日期是哪天？")["mode"] == "refused"
        with patch.dict(os.environ, LLM_API_KEY="test", LLM_BASE_URL=""):
            ask("模型配置故障注入", expected=502)
        with patch.dict(os.environ, LEDGER_MODE="fisco"):
            ask("链适配器缺失故障注入", expected=503)
        call(path, "publisher", data={"base_v": 1}, files={"file": ("award-v2.txt", raw.replace(b"10%", b"8%"))})
        build()
        pending = ask("新版待审")
        assert "10%" in pending["answer"] and pending["sources"][0]["v"] == 1
        approve(2)
        revised = ask("新版生效", chat_id=chat)
        assert "8%" in revised["answer"] and {s["v"] for s in revised["sources"]} == {2}
        follow_up = ask("换版后追问", "那现在呢？", chat_id=chat)
        assert "8%" in follow_up["answer"] and {s["v"] for s in follow_up["sources"]} == {2}
        turns = call(f"/chats/{chat}/turns", method="GET")
        assert turns["total"] == 3 and not turns["items"][0]["result"]["sources"][0]["text"]
        result["history_hidden"] = True
        with connection() as db:
            db.execute("UPDATE docs SET chunks=replace(chunks,'8%%','90%%') WHERE id=%s AND v=2", (doc,))
        assert ask("片段被改为90%")["mode"] == "refused"
        return result


if __name__ == "__main__":
    print(json.dumps(demo(), ensure_ascii=False, indent=2))
