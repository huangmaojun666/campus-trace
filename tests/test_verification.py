import json
import unittest
from datetime import datetime, timezone
from dataclasses import replace
from tests.environment import environment

from fastapi.testclient import TestClient
from backend import main
from backend.ledger import LedgerUnavailable
from backend.fisco import Changed, Receipt, document_id, save_events
from backend.proof import verify_proof
from tests.isolation import isolated, sign_in
from tests.registry_sample import sample


class Verification(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated())
        self.client = self.enterContext(TestClient(main.app))
        self.publisher = sign_in(self.client, "publisher")
        self.reviewer = sign_in(self.client, "reviewer")
        self.student = sign_in(self.client, "student")
        self.kb = self.client.get("/api/v1/knowledge-bases",headers=self.publisher).json()["items"][0]["id"]
        self.key = self.publish()["doc_id"]
        self.base = f"/api/v1/documents/{self.key}"
        self.check = "/versions/1/verification"
        self.proof = "/versions/1/chunks/3/proof"

    def publish(self, **extra):
        data = sample()
        path = "/api/v1/documents"
        body = dict(title=data["title"], kb_id=self.kb)
        if "id" in extra:
            path += "/" + extra["id"] + "/versions"
            body = dict(base_v=self.client.get(path,headers=self.publisher).json()["total"])
        r = self.client.post(path, headers=self.publisher, data=body, files={"file":("policy.txt",data["raw"])})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def review(self, v=1, action="approve"):
        r = self.client.post(f"{self.base}/versions/{v}/review",
                             headers=self.reviewer, json=dict(action=action,comment="审核"))
        self.assertEqual(r.status_code, 200, r.text)

    def get(self, path, headers=None, status=200):
        r = self.client.get(self.base + path, headers=self.publisher if headers is None else headers)
        self.assertEqual(r.status_code, status, r.text)
        if status >= 400:
            self.assertEqual(r.json()["request_id"], r.headers["X-Request-ID"])
        return r.json()

    def test_verification(self):
        pending = self.get(self.check)
        self.assertEqual(set(pending["reasons"]), {"inactive", "unapproved"})
        self.assertFalse(pending["eligible"])
        self.review()
        result = self.get(self.check, self.student)
        self.assertEqual(result["ledger"], "local")
        self.assertEqual(result["reasons"], [])
        self.assertNotIn("tx_hash", result)
        self.assertTrue(result["eligible"])
        for sql, value, reason in (("raw", b"changed", "file_mismatch"),
                                   ("title", "变更标题", "metadata_mismatch"),
                                   ("author_id", "student", "issuer_mismatch")):
            with main.connection() as db:
                db.execute(f"UPDATE docs SET {sql}=%s WHERE id=%s", (value, self.key))
            result = self.get(self.check)
            self.assertIn(reason, result["reasons"])
            self.assertFalse(result["eligible"])
            self.get(self.check, self.student, 404)

    def test_proof(self):
        self.review()
        proof = self.get(self.proof, self.student)
        self.assertTrue(proof["proof_ok"])
        self.assertTrue(verify_proof(json.loads(sample()["chunks"])[2], proof["path"],
                                     proof["root"], chunk=3, count=3))
        chunks = json.loads(sample()["chunks"])
        chunks[2] = "变化的第三段"
        with main.connection() as db:
            db.execute("UPDATE docs SET chunks=%s WHERE id=%s", (json.dumps(chunks), self.key))
        result = self.get(self.proof)
        self.assertFalse(result["proof_ok"])
        self.assertEqual(result["root"], proof["root"])
        self.assertEqual(self.get(self.check)["reasons"], ["chunk_mismatch"])
        self.get(self.proof, self.student, 404)
        self.get(self.proof.replace("/3/", "/4/"), status=404)
        self.get(self.proof.replace("/3/", "/0/"), status=422)

    def test_events(self):
        for path in (self.check, self.proof, "/events"):
            self.get(path, self.student, 404)
            self.get(path, {}, 401)
        self.review()
        self.publish(id=self.key)
        self.assertEqual(self.get("/events", self.student)["total"], 2)
        self.get("/events?v=2", self.student, 404)
        self.review(2, "reject")
        self.assertEqual(self.get("/events", self.student)["total"], 2)
        self.publish(id=self.key)
        self.review(3)
        self.review(3, "revoke")
        self.get(self.check, self.student, 404)
        self.assertEqual(self.get(self.check)["status"], "expired")
        items = self.get("/events")["items"]
        self.assertEqual([r["action"] for r in items],
                         ["废止","通过","已替换","登记","驳回","登记","通过","登记"])
        self.assertEqual(self.get("/events?v=1")["total"], 3)
        self.assertEqual(self.get("/events?page=2&size=2")["items"], items[2:4])
        public = self.get("/events", self.student)["items"]
        self.assertEqual(len(public), 6)
        for event in public:
            self.assertIn(event["actor"], ["发布员", "审核员"])
            self.assertTrue(event["occurred_at"].endswith("Z"))
            self.assertEqual(event["ledger"], "local")
            self.assertNotIn("tx_hash", event)
            self.assertNotIn("block_number", event)
        self.get("/events?size=101", status=422)

    def test_boundaries(self):
        self.review()
        self.get("/versions/0/verification", status=422)
        self.get("/versions/99/verification", status=404)
        with environment(LEDGER_MODE="fisco"):
            for path in (self.check, self.proof, "/events"):
                self.get(path, status=503)
        with main.connection() as db:
            db.execute("UPDATE users SET org_id='academic' WHERE id IN ('publisher','reviewer')")
        for path in (self.check, self.proof, "/events"):
            self.get(path, self.publisher, 404)
            self.get(path, self.reviewer, 404)

    def test_rollback_and_issuer(self):
        self.review()
        with self.assertRaises(RuntimeError):
            with main.session(write=True) as (_, ledger):
                ledger.review(self.key, 1, "revoked", "reviewer")
                raise RuntimeError("rollback")
        self.assertEqual(self.get("/events")["total"], 2)
        with main.connection() as db:
            db.execute("UPDATE users SET enabled=false WHERE id='publisher'")
        self.assertIn("issuer_mismatch", self.get(self.check, self.reviewer)["reasons"])
        self.get(self.check, self.student, 404)
        sources = self.client.post("/api/v1/ask", headers=self.student,
                                   json={"kb_ids":[self.kb],"question": "奖学金申请条件是什么？"}).json()["sources"]
        self.assertNotIn(self.key, [s["doc_id"] for s in sources])

    def test_receipt_isolation(self):
        # 仅测试数据层的幂等写入，构造回执不能出现在 local API。
        event = Changed(document_id(self.key), 1, 1, "0x"+"12"*20)
        receipt = Receipt(True, "0x"+"34"*32, 6, "0x"+"56"*20, (event,))
        when = datetime.now(timezone.utc)
        with main.connection() as db:
            for _ in range(2):
                save_events(db, self.key, receipt, when)
            self.assertEqual(db.execute("SELECT count(*) AS n FROM version_events WHERE ledger='fisco'")
                             .fetchone()["n"], 1)
            with self.assertRaises(LedgerUnavailable):
                save_events(db, self.key, replace(receipt, tx_hash="0x"+"78"*32), when)
        history = self.get("/events")
        self.assertEqual(history["total"], 1)
        self.assertNotIn("tx_hash", history["items"][0])

    def test_broken_chunks(self):
        self.review()
        for value in ("[]", "invalid", "[null]"):
            with main.connection() as db:
                db.execute("UPDATE docs SET chunks=%s WHERE id=%s", (value, self.key))
            self.assertEqual(self.get(self.check)["reasons"], ["chunk_mismatch"])
            self.get(self.proof, status=404)
            self.get(self.check, self.student, 404)
