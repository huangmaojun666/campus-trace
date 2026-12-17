"""python -m contracts.check_evm 仅使用进程内 PyEVM，不连接外部节点。"""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from web3 import Web3, EthereumTesterProvider

from backend.checks import verify_version
from backend.fisco import Changed, FiscoLedger, Receipt, LedgerUnavailable, MissingRecord, RegistryGateway
from backend.ledger import commitment
from tests.registry_sample import sample


class InMemoryClient:
    def __init__(self, registry, signer):
        self.registry = registry
        self.signer = signer
        self.contract = registry.address

    def call(self, method, *args):
        return getattr(self.registry.functions, method)(*args).call()

    def send(self, method, *args):
        fn = getattr(self.registry.functions, method)(*args)
        tx = fn.transact({"from": self.signer, "gas": 1_000_000})
        receipt = self.registry.w3.eth.wait_for_transaction_receipt(tx)
        return self.decode(receipt, method != "setRoles")

    def lookup(self, operation_id, tx_hash, doc, version, state):
        if not tx_hash:
            matches = [e for e in self.registry.events.Changed().get_logs(from_block=0)
                       if e.args.id == doc and e.args.version == version and e.args.state == state
                       and e.args.actor == self.signer]
            if len(matches) != 1:
                return None
            tx_hash = matches[0].transactionHash
        return self.decode(self.registry.w3.eth.get_transaction_receipt(tx_hash), True)

    def decode(self, receipt, changed):
        changes = []
        if changed:
            for event in self.registry.events.Changed().process_receipt(receipt):
                if event.address != self.contract:
                    raise LedgerUnavailable("非目标合约事件")
                changes.append(Changed(**event.args))
        return Receipt(receipt.status == 1, Web3.to_hex(receipt.transactionHash), receipt.blockNumber,
                       receipt.to, tuple(changes))


class Contract(unittest.TestCase):
    def setUp(self):
        w3 = Web3(EthereumTesterProvider())
        admin, publisher, reviewer, outsider = w3.eth.accounts[:4]
        build = Path(__file__).resolve().parents[1] / "build" / "contracts_Registry_sol_Registry"
        abi = json.loads(build.with_suffix(".abi").read_text())
        factory = w3.eth.contract(abi=abi, bytecode=build.with_suffix(".bin").read_text())
        tx = factory.constructor().transact({"from": admin})
        deployed = w3.eth.wait_for_transaction_receipt(tx)
        self.assertEqual(deployed.status, 1)
        registry = w3.eth.contract(address=deployed.contractAddress, abi=abi)
        self.admin, self.pub, self.rev, self.other = [
            FiscoLedger(InMemoryClient(registry, a)) for a in (admin, publisher, reviewer, outsider)]
        # 发布员同时有审核权，用于单独验证合约的独立审核约束。
        self.admin.set_roles(publisher, True, True)
        self.admin.set_roles(reviewer, False, True)
        self.row = dict(sample(), issuer_account=publisher, sync="confirmed", kb_enabled=True)
        self.key = self.row["id"]

    def test_lifecycle(self):
        with self.assertRaises(MissingRecord):
            self.pub.read(self.key, 1)
        tx = self.pub.register(self.row)
        self.assertEqual(self.rev.read(self.key, 1)["status"], "pending")
        self.assertFalse(verify_version(self.row, self.rev)["eligible"])
        self.rev.review(self.key, 1, "active", "reviewer")
        self.assertTrue(verify_version(self.row, self.pub)["eligible"])
        self.assertFalse(verify_version(dict(self.row, issuer_account=self.other.client.signer),
                                        self.pub)["eligible"])
        self.pub.register(dict(self.row, v=2))
        self.assertEqual(self.rev.get_active(self.key), 1)
        self.rev.review(self.key, 2, "rejected", "reviewer")
        self.assertEqual(self.rev.read(self.key, 2)["status"], "rejected")
        self.assertEqual(self.pub.get_active(self.key), 1)
        self.pub.register(dict(self.row, v=3))
        swapped = self.rev.review(self.key, 3, "active", "reviewer")
        self.assertEqual([(e.version, e.state) for e in swapped.changes], [(1, 4), (3, 2)])
        self.assertEqual(self.pub.read(self.key, 1)["status"], "expired")
        self.assertEqual(self.pub.get_active(self.key), 3)
        self.rev.review(self.key, 3, "revoked", "reviewer")
        self.assertEqual(self.pub.read(self.key, 3)["status"], "revoked")
        self.assertEqual(self.pub.get_active(self.key), 0)
        print("PyEVM ONLY", tx.contract, "register", tx.block_number, tx.tx_hash,
              "replace", swapped.block_number, swapped.tx_hash)

    def test_permissions(self):
        with self.assertRaises(LedgerUnavailable):
            self.other.set_roles(self.other.client.signer, True, True)
        with self.assertRaises(LedgerUnavailable):
            self.other.register(self.row)
        self.pub.register(self.row)
        with self.assertRaises(LedgerUnavailable):
            self.pub.review(self.key, 1, "active", "publisher")
        self.assertEqual(self.rev.read(self.key, 1)["status"], "pending")
        self.assertEqual(self.rev.get_active(self.key), 0)

    def test_version_constraints(self):
        with self.assertRaises(LedgerUnavailable):
            self.pub.register(dict(self.row, v=2))
        self.pub.register(self.row)
        with self.assertRaises(LedgerUnavailable):
            self.pub.register(dict(self.row, v=2))
        self.rev.review(self.key, 1, "active", "reviewer")
        self.admin.set_roles(self.other.client.signer, True, False)
        with self.assertRaises(LedgerUnavailable):
            self.other.register(dict(self.row, v=2))
        with self.assertRaises(LedgerUnavailable):
            self.rev.review(self.key, 1, "rejected", "reviewer")
        self.assertEqual(self.pub.get_active(self.key), 1)

    def test_reconcile_gateway(self):
        clients = {x.client.signer: x.client for x in (self.pub, self.rev)}
        gateway = RegistryGateway(self.pub.client.contract, clients.__getitem__)
        for v, action in [(1,"register"), (1,"approve"), (2,"register"), (2,"approve"), (2,"revoke")]:
            account = (self.pub if action == "register" else self.rev).client.signer
            command = SimpleNamespace(operation_id=f"{v}-{action}", doc_id=self.key, v=v,
                                      action=action, account=account, hashes=commitment(self.row))
            self.assertIsNone(gateway.readback(command, None))
            tx = gateway.submit(command)
            result = gateway.readback(command, tx)
            self.assertTrue(result.success)
            self.assertEqual(result, gateway.readback(command, None))
            self.assertEqual(result.owner, self.pub.client.signer)
            self.assertEqual(result.hashes, command.hashes)
            if v == 2 and action == "approve":
                self.assertEqual(result.events, ((self.key,1,"expired"), (self.key,2,"active")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
