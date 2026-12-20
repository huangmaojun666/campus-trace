from dataclasses import replace
import unittest
from unittest.mock import Mock

from backend.checks import verify_version
from backend.fisco import Changed, Receipt, FiscoLedger, RegistryGateway, ZERO, document_id
from backend.ledger import commitment, LedgerUnavailable, MissingRecord
from tests.registry_sample import sample


class Adapter(unittest.TestCase):
    def setUp(self):
        self.client = Mock(signer="0x"+"12"*20, contract="0x"+"34"*20)
        self.ledger = FiscoLedger(self.client)
        self.row = sample()
        self.key = self.row["id"]
        self.doc = document_id(self.key)
        self.hashes = [bytes.fromhex(h) for h in commitment(self.row)]
        self.event = Changed(self.doc, 1, 1, self.client.signer)
        self.receipt = Receipt(True, "0x"+"56"*32, 8, self.client.contract, (self.event,))

    def test_register_bytes_and_receipt(self):
        self.client.send.return_value = self.receipt
        self.assertEqual(self.ledger.register(self.row), self.receipt)
        self.client.send.assert_called_once_with("register", self.doc, 1, *self.hashes)

    def test_unconfirmed(self):
        for invalid in (None, replace(self.receipt, success=False), replace(self.receipt, changes=()),
                        replace(self.receipt, contract=ZERO), replace(self.receipt, tx_hash=""),
                        replace(self.receipt, changes=(replace(self.event, version=2),)),
                        replace(self.receipt, changes=(replace(self.event, actor=ZERO),))):
            self.client.send.return_value = invalid
            with self.assertRaises(LedgerUnavailable):
                self.ledger.register(self.row)
        self.client.send.side_effect = TimeoutError
        with self.assertRaises(LedgerUnavailable):
            self.ledger.register(self.row)

    def test_read_errors(self):
        self.client.call.return_value = [*self.hashes, 0, ZERO]
        with self.assertRaises(MissingRecord):
            self.ledger.read(self.key, 1)
        for invalid in ([], [*self.hashes, -1, ZERO], [*self.hashes, 6, ZERO]):
            self.client.call.return_value = invalid
            with self.assertRaises(LedgerUnavailable):
                self.ledger.read(self.key, 1)
        self.client.call.side_effect = [[*self.hashes, 2, ZERO], 0]
        with self.assertRaises(LedgerUnavailable):
            self.ledger.read(self.key, 1)
        self.client.call.side_effect = TimeoutError
        with self.assertRaises(LedgerUnavailable):
            self.ledger.read(self.key, 1)

    def test_gateway_readback(self):
        gateway = RegistryGateway(self.client.contract, lambda account: self.client)
        cmd = Mock(operation_id="op", account=self.client.signer, doc_id=self.key, v=1,
                   action="register", hashes=commitment(self.row))
        self.client.lookup.return_value = None
        self.assertIsNone(gateway.readback(cmd, None))
        self.client.lookup.return_value = self.receipt
        self.assertFalse(gateway.readback(cmd, "0x"+"00"*32).success)
        self.client.lookup.side_effect = TimeoutError
        with self.assertRaises(ConnectionError):
            gateway.readback(cmd, None)
        self.client.send.assert_not_called()

    def test_reverted_is_traceable_and_never_confirmed(self):
        gateway = RegistryGateway(self.client.contract, lambda account: self.client)
        cmd = Mock(operation_id="op", account=self.client.signer, doc_id=self.key, v=1,
                   action="register", hashes=commitment(self.row))
        failed = replace(self.receipt, success=False, changes=())
        self.client.send.return_value = self.client.lookup.return_value = failed
        tx = gateway.submit(cmd)
        self.assertEqual(tx, failed.tx_hash)
        self.assertFalse(gateway.readback(cmd, tx).success)
        self.client.send.assert_called_once()

    def test_eligibility(self):
        values = dict(active=1, owner=self.client.signer, publishers=True, reviewers=True,
                      records=[*self.hashes, 2, "0x"+"78"*20])
        self.client.call.side_effect = lambda name, *_: values[name]
        row = dict(self.row, issuer_account=self.client.signer, sync="confirmed", kb_enabled=True)
        self.assertTrue(verify_version(row, self.ledger)["eligible"])
        for change in (dict(sync="processing"), dict(sync="failed"), dict(kb_enabled=False),
                       dict(issuer_account=ZERO), dict(org_enabled=False)):
            self.assertFalse(verify_version(row | change, self.ledger)["eligible"])
        values["records"][-1] = self.client.signer
        self.assertIn("unapproved", verify_version(row, self.ledger)["reasons"])
