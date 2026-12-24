from backend import main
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
        self.assertEqual(op["doc_id"], self.doc)
