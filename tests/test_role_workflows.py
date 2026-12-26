"""Role views use isolated fixtures. Never submit a real experiment."""
from tests.test_documents import DocumentCase
from tests.isolation import sign_in


class Workflows(DocumentCase):
    def test_handoff(self):
        admin = sign_in(self.c, "admin")
        review = sign_in(self.c, "reviewer")
        url = self.path + "/publication-summary"
        self.assertEqual(self.c.get(url, headers=self.stu).status_code, 403)
        before = self.c.get(url, headers=self.pub).json()
        doc = self.upload().json()["doc_id"]
        self.assertEqual(self.c.get(url, headers=self.pub).json()["pending"], before["pending"] + 1)
        decision = self.c.post(f"{self.path}/{doc}/versions/1/review", headers=review,
                               json={"action":"approve", "comment":"通过"})
        self.assertEqual(decision.status_code, 200, decision.text)
        self.assertEqual(self.c.get(url, headers=self.pub).json()["active"], before["active"] + 1)
        events = self.c.get("/api/v1/audit-logs", headers=admin, params={"target":doc+"/1"}).json()
        self.assertEqual(len(events["items"]), 2)
        for event in events["items"]:
            self.assertEqual(event["final_result"], "confirmed")
            self.assertEqual(event["document_title"], "校规")
        page = self.c.get(self.kb_path, headers=self.pub, params={"stats":True}).json()
        kb = next(item for item in page["items"] if item["id"] == self.kb)
        self.assertEqual(kb["active_count"], 1)
        self.assertGreater(kb["chunk_count"], 0)
        self.assertEqual(self.c.get("/api/v1/users?bound=true", headers=admin).json()["total"], 0)

    def test_history_and_diagnostics(self):
        admin = sign_in(self.c, "admin")
        question = "没有相关制度时能回答吗？"
        result = self.c.post("/api/v1/ask", headers=self.stu,
                             json=dict(kb_ids=[self.kb], question=question, start_chat=True))
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["mode"], "refused")
        chat = self.c.get("/api/v1/chats", headers=self.stu).json()["items"][0]
        self.assertEqual((chat["last_question"], chat["turn_count"]), (question, 1))
        dashboard = self.c.get("/api/v1/dashboard", headers=admin).json()
        self.assertEqual(dashboard["quality"]["timed"], 1)
        self.assertEqual(dashboard["diagnostics"][0]["failure"], "no_documents")
        self.assertNotIn(question, str(dashboard))

    def test_preflight(self):
        config = dict(dataset_id="campus-v1", scenes=["normal"], groups=["plain","central"],
                      repeats=3, top_k=3, seed=42)
        url = "/api/v1/experiments/preflight"
        self.assertEqual(self.c.post(url, headers=self.stu, json=config).status_code, 403)
        admin = sign_in(self.c, "admin")
        self.c.put("/api/v1/model-settings", headers=admin, json=dict(model="mock-local", base_url="http://localhost/v1")).raise_for_status()
        check = self.c.post(url, headers=admin, json=config)
        self.assertEqual(check.status_code, 200, check.text)
        self.assertGreater(check.json()["total"], 0)
        config["groups"] = ["chain"]
        self.assertEqual(self.c.post(url, headers=admin, json=config).status_code, 503)
