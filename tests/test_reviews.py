from concurrent.futures import ThreadPoolExecutor

from backend import main
from tests.isolation import sign_in
from tests.test_documents import DocumentCase


class Reviews(DocumentCase):
    def setUp(self):
        super().setUp()
        self.reviewer = sign_in(self.c, "reviewer")
        self.doc = self.upload().json()["doc_id"]
        self.path_v = f"{self.path}/{self.doc}/versions"

    def decide(self, v=1, action="approve", comment="复核完成", headers=None):
        return self.c.post(f"{self.path_v}/{v}/review", headers=headers or self.reviewer,
                           json=dict(action=action, comment=comment))

    def test_switch_and_revoke(self):
        self.assertEqual(self.decide().json()["reviewer_id"], "reviewer")
        self.assertEqual(self.revise(self.doc).json()["v"], 2)
        self.assertEqual(self.listing(self.stu, kb_id=self.kb)["items"][0]["latest_v"], 1)
        self.assertEqual(self.decide(2).json()["status"], "active")
        history = self.c.get(self.path_v, headers=self.reviewer).json()["items"]
        self.assertEqual([x["status"] for x in history], ["active","expired"])
        self.assertEqual(history[0]["comment"], "复核完成")
        self.assertIn("reviewed_at", history[0])
        self.assertEqual(self.c.get(self.path_v+"/1", headers=self.stu).status_code, 404)
        public = self.c.get(self.path_v+"/2", headers=self.stu).json()
        self.assertEqual(public["text"], "new")
        self.assertNotIn("comment", public["version"])
        self.assertNotIn("reviewer_id", public["version"])
        self.assertEqual(self.decide(2,"revoke"," ").status_code, 422)
        self.assertEqual(self.decide(2,"revoke","废止").json()["status"], "revoked")
        self.assertFalse(self.listing(self.stu,kb_id=self.kb)["items"])
        with main.connection() as db:
            actions = db.execute("SELECT action FROM reviews WHERE doc_id=%s ORDER BY seq", (self.doc,))
            self.assertEqual([r["action"] for r in actions], ["approve","approve","revoke"])

    def test_reject_and_tamper(self):
        self.assertEqual(self.decide().status_code, 200)
        self.revise(self.doc)
        with main.connection() as db:
            db.execute("UPDATE docs SET raw='tampered' WHERE id=%s AND v=2", (self.doc,))
        self.assertEqual(self.decide(2).status_code, 409)
        self.assertEqual(self.decide(2,"reject"," ").status_code, 422)
        self.assertEqual(self.decide(2,"reject","内容不符").json()["status"], "rejected")
        self.assertEqual(self.decide(2).status_code, 409)
        self.assertEqual(self.listing(self.stu, kb_id=self.kb)["items"][0]["active_v"], 1)
        self.assertEqual(self.revise(self.doc).status_code, 409)
        self.assertEqual(self.revise(self.doc,2).json()["v"], 3)

    def test_permissions_and_concurrency(self):
        for headers in [self.stu, self.pub, sign_in(self.c,"admin")]:
            self.assertEqual(self.decide(headers=headers).status_code, 403)
        with main.connection() as db:
            db.execute("UPDATE users SET role='reviewer' WHERE id='publisher'")
        self.assertEqual(self.decide(headers=self.pub).status_code, 403)
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _: self.decide().status_code, range(2)))
        self.assertEqual(sorted(statuses), [200,409])
        with main.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM reviews WHERE doc_id=%s",
                                        (self.doc,)).fetchone()["n"], 1)
