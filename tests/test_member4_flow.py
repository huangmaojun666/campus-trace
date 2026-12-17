"""从空库开始，用学生、发布员、独立审核员和管理员走完全部 K/D 接口。"""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import main
from tests.isolation import isolated, sign_in


class Member4Flow(unittest.TestCase):
    def test_scholarship(self):
        self.enterContext(isolated(with_samples=False))
        self.enterContext(patch.dict(os.environ, LLM_API_KEY=""))
        client = self.enterContext(TestClient(main.app))
        tokens = {role:sign_in(client,role) for role in ("student","publisher","reviewer","admin")}

        def call(method, path, role="student", status=200, **kwargs):
            url = "/api/v1" + path if path != "/api/ask" else path
            response = client.request(method, url, headers=tokens[role], **kwargs)
            self.assertEqual(response.status_code, status, response.text[:300])
            self.assertEqual(response.headers["cache-control"], "no-store")
            if status >= 400:
                self.assertEqual(response.json()["request_id"], response.headers["x-request-id"])
            return response.content if path.endswith("/file") and status == 200 else response.json()

        def ask():
            return call("POST","/api/ask",json={"question":"奖学金申请条件是什么？"})

        bases = "/knowledge-bases"
        self.assertEqual(call("GET",bases)["total"], 0)
        body = dict(name="奖助学金",category="学生事务",org_id="student-office")
        kb = call("POST",bases,"publisher",json=body)["id"]
        detail = bases+"/"+kb
        self.assertEqual(call("GET",bases+"?enabled=true&page=1&size=100")["items"][0]["id"],kb)

        title = "校级奖学金评审办法"
        raw = "校级奖学金申请条件包括学年成绩排名位于专业前 10%，且本学年无纪律处分。\n奖学金申请材料包括申请表和成绩单。\n申请材料交至学生处。\n".encode()
        new = raw.replace(b"10%",b"8%")
        first = call("POST","/documents","publisher",data=dict(kb_id=kb,title=title),
                     files={"file":("award-v1.txt",raw)})
        self.assertEqual(first["status"],"pending")
        self.assertEqual(first["file_hash"],"298ca466d9ad51854d3c8e32db630bf97282defe1e249a615000ac24939dafc7")
        self.assertNotIn("tx_hash", first)
        key = first["doc_id"]
        root = "/documents/"+key
        versions = root+"/versions"
        active = "/documents?status=active&kb_id="+kb
        self.assertEqual(call("GET",detail)["document_count"],0)
        self.assertFalse(ask()["sources"])

        def approve(v):
            return call("POST", f"{versions}/{v}/review", "reviewer", json=dict(action="approve",comment="复核"))

        self.assertEqual(approve(1)["status"],"active")
        second = call("POST",versions,"publisher",data=dict(base_v="1"),files={"file":("award-v2.txt",new)})
        self.assertEqual(second["doc_id"],key)
        self.assertEqual(second["file_hash"],"045626618bd4a98ec4701dea98ece0cb0c911be73b286f27ced662f6d17b51e9")
        call("POST",versions,"publisher",409,data=dict(base_v="1"),files={"file":("new.txt",new)})
        self.assertEqual(call("GET",active)["items"][0]["latest_v"],1)
        self.assertEqual(call("GET","/documents?status=pending","reviewer")["items"][0]["latest_v"],2)
        self.assertEqual(call("GET",versions,"reviewer")["total"],2)
        call("GET",versions+"/2",status=404)
        self.assertIn("10%",ask()["answer"])
        self.assertEqual(approve(2)["status"],"active")
        main.initialize()
        self.assertEqual(call("GET",active)["items"][0]["active_v"],2)
        self.assertEqual(call("GET",detail)["document_count"],1)
        call("GET",versions+"/1/file",status=404)
        self.assertEqual(call("GET",versions+"/2/file"),new)
        self.assertEqual(call("GET",versions+"/2")["chunk_count"],3)
        changes = call("GET",root+"/diff?from_v=1&to_v=2","publisher")["changes"]
        self.assertEqual([item["line"] for item in changes],[1])
        answer = ask()
        self.assertIn("8%",answer["answer"])
        self.assertEqual({(hit["id"],hit["v"]) for hit in answer["sources"]},{(key,2)})
        call("PATCH",detail,"publisher",json={"enabled":False})
        self.assertFalse(ask()["sources"])
        call("GET",versions+"/2/file",status=404)
        call("DELETE",detail,"admin",409)
        empty = call("POST",bases,"admin",json=dict(body,name="空库"))
        self.assertEqual(call("DELETE",bases+"/"+empty["id"],"admin"),{"ok":True})
