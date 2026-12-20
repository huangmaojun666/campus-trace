"""网关仅存在于隔离测试中，不代表 FISCO 实测。"""
import os
from unittest.mock import Mock, patch

from backend import main
from backend.ledger_sync import Receipt, reconcile
from tests.isolation import sign_in
from tests.test_documents import DocumentCase


class LedgerSync(DocumentCase):
    def latest(self):
        with main.connection() as db:
            return db.execute("""SELECT * FROM ledger_operations WHERE doc_id=%s
                                 ORDER BY created_at DESC LIMIT 1""", (self.doc,)).fetchone()

    def test_local_has_no_transaction(self):
        self.doc = self.upload().json()["doc_id"]
        op = self.latest()
        self.assertEqual((op["mode"],op["sync"],op["tx_hash"]), ("local","confirmed",None))
        with self.assertRaises(ValueError):
            reconcile(op["id"], Mock())

    def prepare_gateway(self):
        # 仅测试事务边界。生产入口仍拒绝在无适配器时启动 fisco。
        self.enterContext(patch.dict(os.environ, LEDGER_MODE="fisco"))
        self.assertEqual(self.upload().status_code, 503)
        with main.connection() as db:
            db.execute("UPDATE users SET account=id WHERE role IN ('publisher','reviewer')")
        self.reviewer = sign_in(self.c, "reviewer")
        first = self.upload().json()
        self.doc = first["doc_id"]
        self.hashes = first["file_hash"],first["merkle_root"],first["meta_hash"]
        self.assertEqual(first["sync"], "processing")
        self.gateway = Mock(contract_address="registry")
        self.gateway.submit.return_value = "tx1"

    def receipt(self, state, tx, account, active=0, success=True):
        return Receipt(tx, 9, "registry", account, ((self.doc,1,state),),
                       self.hashes, active, "publisher", success)

    def test_timeout_and_idempotence(self):
        self.prepare_gateway()
        op = self.latest()
        self.gateway.submit.side_effect = TimeoutError()
        self.assertEqual(reconcile(op["id"],self.gateway), "processing")
        self.assertEqual(self.revise(self.doc).status_code, 409)
        self.gateway.readback.return_value = self.receipt("pending","tx1","publisher")
        self.assertEqual(reconcile(op["id"],self.gateway), "confirmed")
        self.assertEqual(reconcile(op["id"],self.gateway), "confirmed")
        self.gateway.submit.assert_called_once()
        self.assertEqual(self.latest()["block_number"],9)
        self.assertEqual(self.listing(self.stu, kb_id=self.kb)["total"], 0)

    def test_failed_approval_never_publishes(self):
        self.prepare_gateway()
        self.gateway.readback.return_value = self.receipt("pending","tx1","publisher")
        reconcile(self.latest()["id"],self.gateway)
        r = self.c.post(f"{self.path}/{self.doc}/versions/1/review", headers=self.reviewer,
                        json=dict(action="approve",comment="ok"))
        self.assertEqual(r.json()["status"], "pending")
        self.assertEqual(r.json()["sync"], "processing")
        op = self.latest()
        self.gateway.submit.return_value = "tx2"
        self.gateway.readback.return_value = self.receipt("active","tx2","reviewer",1,False)
        self.assertEqual(reconcile(op["id"],self.gateway), "failed")
        self.assertEqual(self.listing(self.stu, kb_id=self.kb)["total"], 0)
        self.assertEqual(self.listing(self.pub, kb_id=self.kb, status="pending")["total"], 1)
        self.gateway.readback.return_value = self.receipt("active","tx2","reviewer",1)
        self.assertEqual(reconcile(op["id"],self.gateway), "confirmed")
        self.assertEqual(self.gateway.submit.call_count,2)
        # 回执已确认也必须独立查链。没有真实合约配置时不能只靠数据库放行。
        with patch.dict(os.environ, FISCO_CONTRACT=""):
            self.assertEqual(self.c.get(self.path, headers=self.stu, params={"kb_id": self.kb}).status_code, 503)
        with patch("backend.catalog.chain_ledger") as read:
            ledger = read.return_value
            ledger.kind = "fisco"
            ledger.read.return_value = dict(zip(("file_hash","merkle","meta_hash"), self.hashes),
                                            status="active")
            ledger.identities.return_value = (True, True)
            self.assertEqual(self.listing(self.stu, kb_id=self.kb)["items"][0]["active_v"],1)
            ledger.read.assert_called_once_with(self.doc, 1)
