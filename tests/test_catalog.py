import unittest
from tests.environment import environment

from fastapi.testclient import TestClient

from backend import main
from tests.isolation import isolated, sign_in


class Catalog(unittest.TestCase):
    path = "/api/v1/knowledge-bases"
    body = dict(name="奖助学金", category="学生事务", org_id="student-office")

    def setUp(self):
        self.enterContext(isolated())
        self.enterContext(environment(LLM_API_KEY=""))
        self.client = self.enterContext(TestClient(main.app))
        self.tokens = {}

    def call(self, method="GET", suffix="", role="publisher", status=200, body=None):
        if role and role not in self.tokens:
            self.tokens[role] = sign_in(self.client, role)
        r = self.client.request(method, self.path+suffix, headers=self.tokens.get(role), json=body)
        self.assertEqual(r.status_code, status, r.text)
        if status >= 400:
            self.assertEqual(r.json()["request_id"], r.headers["x-request-id"])
        return r.json()

    def test_crud_and_filters(self):
        self.call(role=None, status=401)
        self.call(suffix="?size=101", status=422)
        self.call(suffix="?page=0", status=422)
        kb = self.call("POST", body=self.body)
        self.assertEqual(kb, dict(self.body, enabled=True, id=kb["id"], document_count=0))
        key = "/" + kb["id"]
        page = self.call(suffix="?q=奖&category=学生事务&org_id=student-office&enabled=true&size=1")
        self.assertEqual(page, dict(items=[kb], total=1, page=1, size=1))
        self.assertEqual(self.call(suffix="?page=2&size=1")["total"], 2)
        self.call("POST", body=self.body, status=409)
        self.call("POST", body=dict(self.body, category=" "), status=422)
        for bad in ({}, {"enabled": None}, {"org_id":"cs"}, {"name":"  "}):
            self.call("PATCH", key, body=bad, status=422)
        edited = self.call("PATCH", key, "admin", body=dict(name=" 新名称 ", category="奖助", enabled=False))
        self.assertEqual(self.call(suffix="?enabled=false")["items"], [edited])
        self.assertEqual(edited["name"], "新名称")
        self.assertEqual(self.call(suffix=key), edited)
        self.call(suffix=key, role="student", status=404)
        with main.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM audit_logs WHERE target=%s",
                                        (kb["id"],)).fetchone()["n"], 2)

    def test_org_and_role(self):
        bases = self.call(role="student")["items"]
        self.assertEqual(len(bases), 3)
        other = "/" + next(k["id"] for k in bases if k["org_id"] == "cs")
        for role in ("student", "reviewer"):
            self.call("POST", role=role, body=self.body, status=403)
            self.call("PATCH", other, role, 403, {"enabled": False})
        for role in ("publisher", "admin"):
            self.call("POST", role=role, body=dict(self.body, org_id="cs"), status=403)
            self.call("PATCH", other, role, 403, {"enabled": False})
        self.call(suffix=other, status=404)
        self.assertEqual(self.call(suffix="?org_id=cs")["total"], 0)
        with main.connection() as db:
            db.execute("UPDATE orgs SET enabled=false WHERE id='cs'")
        self.call(suffix=other, role="student", status=404)

    def test_document_visibility(self):
        key = "/" + self.call()["items"][0]["id"]
        student = self.call(suffix=key, role="student")
        self.assertEqual(student["document_count"], 1)
        docs = "/api/v1/documents"
        pub = self.tokens["publisher"]
        stu = self.tokens["student"]
        doc = self.client.get(docs, headers=pub).json()["items"][0]["id"]
        body = dict(data=dict(title="制度", kb_id=key[1:]), files={"file":("new.txt",b"new")})
        self.assertEqual(self.client.post(f"{docs}/{doc}/versions", headers=pub, data={"base_v":1},
                                         files=body["files"]).status_code, 200)
        self.assertEqual(self.client.post(docs, headers=pub, **body).status_code, 200)
        main.initialize()
        self.assertEqual(self.call(suffix=key)["document_count"], 2)
        self.assertEqual(self.call(suffix=key, role="student"), student)
        self.call("PATCH", key, body={"enabled":False})
        self.assertFalse(any(x["id"] == doc for x in self.client.get(docs, headers=stu).json()["items"]))
        self.assertEqual(self.client.post(docs, headers=pub, **body).status_code, 409)
        question = {"kb_ids":[key[1:]],"question":"奖学金申请条件是什么？"}
        self.assertEqual(self.client.post("/api/v1/ask", headers=stu, json=question).status_code,404)
        self.call("PATCH", key, body={"enabled":True})
        self.assertTrue(self.client.post("/api/v1/ask", headers=stu, json=question).json()["sources"])
        with main.connection() as db:
            db.execute("UPDATE docs SET raw='bad' WHERE id=%s", (doc,))
        self.assertEqual(self.call(suffix=key, role="student")["document_count"], 0)
