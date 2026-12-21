"""隔离 schema 下的接口回归。真实交易另由 chain.registry.acceptance 验收。"""
import os
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from backend import fisco, main
from backend.ledger import LedgerUnavailable, MissingRecord
from backend.ledger_sync import Receipt, process_queue
from tests.isolation import isolated, sign_in
from tests.registry_sample import sample
from tests.test_documents import DocumentCase


class IntegratedFlow(DocumentCase):
    def test_disabled_publisher_and_repeat_upgrade(self):
        raw = sample()["raw"]
        key = self.upload(raw).json()["doc_id"]
        path = f"{self.path}/{key}/versions/1"
        reviewer = sign_in(self.c, "reviewer")
        self.assertEqual(self.c.post(path + "/review", headers=reviewer,
                                     json={"action": "approve", "comment": "ok"}).status_code, 200)
        chat = self.c.post("/api/v1/chats", headers=self.stu,
                           json=dict(kb_ids=[self.kb], title="校规")).json()["id"]
        query = dict(kb_ids=[self.kb], chat_id=chat, question="学年成绩排名专业前")

        def ask():
            return self.c.post("/api/v1/ask", headers=self.stu, json=query).json()

        self.assertIn("10%", ask()["answer"])
        with main.connection() as db:
            vector = db.execute("SELECT to_regclass('chunk_vectors') AS t").fetchone()["t"]
            if vector:
                db.execute("""INSERT INTO chunk_vectors(doc_id,v,chunk,model,revision,dim,content_hash,embedding)
                    VALUES(%s,1,1,'fixture','1',2,'sample','[1,0]')""", (key,))
        main.initialize()
        main.initialize()
        with main.connection() as db:
            if vector:
                self.assertEqual(db.execute("SELECT count(*) AS n FROM chunk_vectors WHERE doc_id=%s",
                                            (key,)).fetchone()["n"], 1)
            db.execute("UPDATE users SET enabled=false WHERE id='publisher'")
        self.assertEqual(self.listing(self.stu, kb_id=self.kb)["total"], 0)
        self.assertEqual(self.c.get(self.kb_path+"/"+self.kb, headers=self.stu).json()["document_count"], 0)
        self.assertEqual(self.c.get(path+"/file", headers=self.stu).status_code, 404)
        turns = self.c.get(f"/api/v1/chats/{chat}/turns", headers=self.stu).json()
        self.assertEqual(turns["total"], 1)
        self.assertEqual(turns["items"][0]["result"]["sources"][0]["text"], "")
        self.assertEqual(ask()["mode"], "refused")


class BoundLedger(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated(with_samples=False))
        self.enterContext(patch.dict(os.environ, LEDGER_MODE="fisco", FISCO_CONTRACT="registry",
                                     LLM_API_KEY="", EMBEDDING_BASE_URL=""))
        self.ledger = self.enterContext(patch.object(main, "chain_ledger")).return_value
        self.ledger.kind = "fisco"
        with main.connection() as db:
            db.execute("UPDATE users SET account=upper(id) WHERE role IN ('publisher','reviewer')")
        self.client = self.enterContext(TestClient(main.app))
        self.pub = sign_in(self.client, "publisher")
        self.kb = self.client.post("/api/v1/knowledge-bases", headers=self.pub,
            json=dict(name="绑定库", category="规章", org_id="student-office")).json()["id"]
        self.gateway = Mock(contract_address="registry")
        self.gateway.submit.side_effect = lambda cmd: cmd.operation_id
        self.gateway.readback.side_effect = lambda cmd, tx: Receipt(
            tx or cmd.operation_id, 9, "registry", cmd.account, ((cmd.doc_id, 1, "pending"),),
            cmd.hashes, 0, "publisher", True)

    def upload(self):
        row = self.client.post("/api/v1/documents", headers=self.pub,
            data=dict(title="奖学金评审办法", kb_id=self.kb),
            files={"file": ("rule.txt", sample()["raw"])}).json()
        with main.connection() as db:
            op = db.execute("SELECT id FROM ledger_operations WHERE doc_id=%s",
                            (row["doc_id"],)).fetchone()["id"]
        return row, op

    def test_queue_isolation_and_no_resend(self):
        first, a = self.upload()
        _, b = self.upload()
        with self.assertRaises(ValueError):
            process_queue(self.gateway, readback=a)
        with self.assertRaises(RuntimeError):
            process_queue(Mock(contract_address="different"))
        with main.connection() as db:
            db.execute("UPDATE docs SET chunks='invalid' WHERE id=%s", (first["doc_id"],))
        self.assertEqual(process_queue(self.gateway), {a: "unavailable", b: "confirmed"})
        self.gateway.submit.assert_called_once()
        self.assertEqual(self.gateway.submit.call_args.args[0].operation_id, b)
        with main.connection() as db:
            db.execute("UPDATE docs SET chunks=%s WHERE id=%s", (sample()["chunks"], first["doc_id"]))
        self.gateway.submit.side_effect = TimeoutError()
        self.assertEqual(process_queue(self.gateway), {a: "processing"})
        self.assertEqual(process_queue(self.gateway, readback=a), {a: "confirmed"})
        self.assertEqual(process_queue(self.gateway), {})
        self.assertEqual(self.gateway.submit.call_count, 2)

    def test_question_verifier_and_missing_records(self):
        row, op = self.upload()
        student = sign_in(self.client, "student")

        def ask():
            return self.client.post("/api/v1/ask", headers=student,
                json=dict(kb_ids=[self.kb], question="学年成绩排名专业前"))

        self.assertEqual(ask().json()["mode"], "refused")
        self.ledger.read.assert_not_called()
        self.assertEqual(process_queue(self.gateway), {op: "confirmed"})
        self.ledger.read.side_effect = MissingRecord()
        self.assertEqual(ask().json()["mode"], "refused")
        self.ledger.read.side_effect = LedgerUnavailable()
        self.assertEqual(ask().status_code, 503)
        self.ledger.read.side_effect = None
        self.ledger.read.return_value = dict(status="active", file_hash=row["file_hash"],
            merkle=row["merkle_root"], meta_hash=row["meta_hash"])
        self.ledger.identities.side_effect = lambda d, r: (d["issuer_account"] == "PUBLISHER", True)
        self.assertEqual(ask().json()["mode"], "refused")  # 只有登记回执
        key = row["doc_id"]
        result = self.client.post(f"/api/v1/documents/{key}/versions/1/review",
            headers=sign_in(self.client, "reviewer"), json=dict(action="approve", comment="ok"))
        self.assertEqual(result.json()["sync"], "processing")

        def approval(cmd, tx):
            change = fisco.Changed(fisco.document_id(key), 1, 2, "reviewer")
            raw = fisco.Receipt(True, tx, 10, "registry", (change,), "2026-12-20T01:00:00+00:00")
            return fisco.Confirmation(tx, 10, "registry", "reviewer", ((key, 1, "active"),),
                                      cmd.hashes, 1, "publisher", True, raw)

        self.gateway.readback.side_effect = approval
        self.assertEqual(list(process_queue(self.gateway).values()), ["confirmed"])
        self.ledger.identities.reset_mock()
        answer = ask().json()
        self.assertIn("10%", answer["answer"])
        self.assertEqual(answer["sources"][0]["ledger"], "fisco")
        self.assertEqual(self.ledger.identities.call_count, 2)
        with main.connection() as db:
            db.execute("UPDATE users SET org_id='academic' WHERE id='publisher'")
        self.assertEqual(ask().json()["mode"], "refused")
