import os
import unittest
from tests.environment import environment

from fastapi.testclient import TestClient
from backend import main
from tests.isolation import sign_in, isolated

V1 = "/api/v1"


class Identity(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated())
        self.enterContext(environment(LLM_API_KEY=""))
        self.c = self.enterContext(TestClient(main.app))
        self.admin = sign_in(self.c, "admin")
        self.student = sign_in(self.c, "student")
        self.publisher = sign_in(self.c, "publisher")
        self.reviewer = sign_in(self.c, "reviewer")
        self.credentials = dict(username="test-user", password="test-password")
        self.body = dict(**self.credentials, display_name="测试账号", role="publisher", org_id="student-office")
        self.kb = self.c.get("/api/v1/knowledge-bases",headers=self.publisher).json()["items"][0]["id"]
        self.file = dict(data=dict(title="校规", kb_id=self.kb), files={"file":("new.txt",b"new content")})

    def call(self, method, path, status=200, headers=None, **kwargs):
        response = self.c.request(method, V1 + path, headers=self.admin if headers is None else headers, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        data = response.json()
        if status >= 400:
            self.assertEqual(set(data), {"code", "message", "request_id"})
            self.assertEqual(data["request_id"], response.headers["X-Request-ID"])
        return data

    def login(self):
        session = self.call("POST", "/auth/login", headers={}, json=self.credentials)
        self.assertNotIn("password", str(session))
        return {"Authorization": "Bearer " + session["access_token"]}

    def test_bootstrap(self):
        with environment(INITIAL_ADMIN_PASSWORD="changed-on-restart"):
            main.initialize()
            self.credentials = dict(username="admin",password="first-login")
            headers = self.login()
            self.assertEqual(self.call("GET","/users",headers=headers)["total"],4)
            self.call("PATCH","/orgs/academic",headers=headers,json={"enabled":False})
            self.assertEqual(len(self.c.get("/api/v1/documents",headers=headers).json()["items"]),3)
        items = self.c.get("/api/v1/documents",headers=self.student).json()["items"]
        self.assertEqual(len(items),2)
        self.assertFalse(self.c.post("/api/v1/ask",headers=self.student,
                                     json={"kb_ids":[self.kb],"question":"请假超过几天需要审批？"}).json()["sources"])

    def test_session(self):
        self.call("POST", "/users", json=self.body)
        self.call("POST", "/auth/login", 401, {}, json=dict(self.credentials, password="wrong"))
        first, second = self.login(), self.login()
        self.assertEqual(self.call("GET", "/auth/me", headers=first)["role"], "publisher")
        self.assertTrue(self.call("POST", "/auth/logout", headers=first)["ok"])
        self.call("POST", "/auth/logout", 401, first)
        self.call("GET", "/auth/me", 401, first)
        self.call("GET", "/auth/me", headers=second)
        with main.connection() as db:
            db.execute("UPDATE auth_sessions SET expires_at=now()")
        self.call("GET", "/auth/me", 401, second)

    def test_register(self):
        body = dict(self.credentials)
        for invalid in ({"username":" "}, {"display_name":"小林"}, {"password":"short"},
                        {"role":"admin"}, {"org_id":"cs"}, {"account":"untrusted"}):
            self.call("POST", "/auth/register", 422, {}, json=body | invalid)
        self.call("POST", "/auth/register", 409, {}, json=dict(body,username="admin"))
        session = self.call("POST", "/auth/register", headers={}, json=body)
        self.assertNotIn("password", str(session))
        user = session["user"]
        self.assertEqual(user["display_name"], body["username"])
        self.assertEqual((user["role"],user["org_id"]),("student","student-office"))
        headers = {"Authorization":"Bearer "+session["access_token"]}
        self.assertEqual(self.call("GET","/auth/me",headers=headers),user)
        self.call("GET","/users",403,headers)
        self.call("POST","/auth/register",409,{},json=body)
        self.call("POST","/auth/logout",headers=headers)
        self.assertEqual(self.call("GET","/auth/me",headers=self.login()),user)
        events = self.call("GET","/audit-logs?action=user.register")
        self.assertEqual(events["items"][0]["actor_id"],user["id"])

    def test_upgrade(self):
        with main.connection() as db:
            db.execute("""ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL,
                          ADD COLUMN demo boolean NOT NULL DEFAULT false""")
            db.execute("ALTER TABLE users ADD CHECK(demo = (password_hash IS NULL))")
            db.execute("""INSERT INTO users(id,username,display_name,role,org_id,demo)
                          VALUES('old','old','旧发布员','publisher','student-office',true)""")
            db.execute("INSERT INTO auth_sessions VALUES('old','old',now())")
            db.execute("UPDATE docs SET author_id='old'")
        main.initialize()
        main.initialize()
        with main.connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM users WHERE id='old'").fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM auth_sessions WHERE user_id='old'").fetchone())
            self.assertNotIn("demo",db.execute("SELECT * FROM users LIMIT 1").fetchone())
        items = self.c.get("/api/v1/documents",headers=self.student).json()["items"]
        self.assertEqual(len(items),3)
        self.assertTrue(all(item["active_v"] for item in items))

    def test_users(self):
        uid = self.call("POST", "/users", json=self.body)["id"]
        self.call("POST", "/users", 409, json=self.body)
        self.call("GET", "/users", 403, self.student)
        users = self.call("GET", "/users?q=test&role=publisher&org_id=student-office&size=1")
        self.assertEqual(users["total"], 1)
        self.assertNotIn("password", str(users))
        self.call("PATCH", "/users/"+uid, 400, json={})
        headers = self.login()
        self.call("PATCH", "/users/"+uid, json={"enabled":False,"account":"example"})
        self.call("GET", "/auth/me", 401, headers)
        self.call("POST", "/auth/login", 401, {}, json=self.credentials)

    def test_orgs(self):
        self.call("GET", "/orgs", 401, {})
        self.call("GET", "/orgs?size=101", 422)
        self.call("POST", "/orgs", 403, self.publisher, json={"name":"测试处"})
        org = self.call("POST", "/orgs", json={"name":"测试处"})["id"]
        self.call("POST", "/orgs", 409, json={"name":"测试处"})
        self.call("PATCH", "/orgs/"+org, 400, json={})
        self.call("POST", "/users", json=dict(self.body, org_id=org))
        headers = self.login()
        self.call("PATCH", "/orgs/"+org, json={"enabled":False})
        self.call("GET", "/auth/me", 401, headers)
        self.assertEqual(self.call("GET", "/orgs", headers=self.student)["total"], 3)
        self.call("PATCH", "/orgs/student-office", json={"name":"学工处"})
        main.initialize()
        self.assertTrue(all(d["active_v"] for d in self.c.get("/api/v1/documents",headers=self.publisher).json()["items"]))

    def test_permissions(self):
        docs = "/api/v1/documents"
        self.assertEqual(self.c.get(docs).status_code, 401)
        self.assertEqual(self.c.post("/api/v1/ask",json={"question":"校规"}).status_code, 401)
        items = self.c.get(docs, headers=self.student).json()["items"]
        other = next(d for d in items if d["org_id"] == "academic")
        self.assertEqual(self.c.post(docs,headers=self.publisher, data={"title":"校规","kb_id":other["kb_id"]},
                                     files=self.file["files"]).status_code,403)
        self.assertEqual(self.c.post(f"{docs}/{other['id']}/versions",headers=self.publisher,data={"base_v":1},
                                     files=self.file["files"]).status_code,403)
        for headers in (self.admin,self.student,self.reviewer):
            self.assertEqual(self.c.post(docs, headers=headers, **self.file).status_code, 403)
        uid = self.call("POST", "/users", json=self.body)["id"]
        key = self.c.post(docs,headers=self.login(),**self.file).json()["doc_id"]
        self.assertEqual(len(self.c.get(docs,headers=self.student).json()["items"]),3)
        self.call("PATCH","/users/"+uid,json={"role":"reviewer"})
        for headers in (self.admin,self.student,self.publisher,self.login()):
            self.assertEqual(self.c.post(f"{docs}/{key}/versions/1/review", headers=headers,
                                         json={"action":"approve","comment":"审核"}).status_code,403)
        self.assertEqual(self.c.post(f"{docs}/{other['id']}/versions/1/review", headers=self.reviewer,
                                     json={"action":"revoke","comment":"废止"}).status_code,403)

    def test_stats_and_audit(self):
        self.call("GET", "/dashboard",403,self.publisher)
        self.call("GET", "/audit-logs",403,self.student)
        self.call("GET", "/dashboard?days=0",422)
        key = self.c.get("/api/v1/documents",headers=self.publisher).json()["items"][0]["id"]
        response = self.c.post(f"/api/v1/documents/{key}/versions",headers=self.publisher,data={"base_v":1},files=self.file["files"])
        self.c.post("/api/v1/ask",headers=self.student,json={"kb_ids":[self.kb],"question":"奖学金申请条件是什么？"})
        stats = self.call("GET", "/dashboard?days=2")
        self.assertEqual([stats[k] for k in ("documents","questions","verified","checks","blocked")],[3,1,1,1,0])
        self.assertEqual(len(stats["daily"]),2)
        self.assertEqual(stats["daily"][-1]["questions"],1)
        path = f"/audit-logs?actor_id=publisher&action=document.publish&target={key}/2"
        events = self.call("GET",path)
        event = events["items"][0]
        self.assertEqual(event["request_id"],response.headers["X-Request-ID"])
        self.assertEqual(self.call("GET",path+"&until="+event["created_at"])["total"],0)
        self.assertEqual(self.call("GET",path+"&since="+event["created_at"])["total"],1)
        self.assertNotIn(self.publisher["Authorization"].split()[1],str(events))
