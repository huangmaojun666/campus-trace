"""B01–B04 HTTP 契约及链数据核验。隔离登录和节点，进入真实的路由与解析代码。"""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auth, main
from backend.chain_client import CHANGED, ZERO, ChainError, Endpoint

BASE = "/api/v1/chain"
TX = "0x" + "ab" * 32
BLOCK = "0x" + "cd" * 32
CONTRACT = "0x" + "42" * 20
ACTOR = "0x" + "13" * 20
RECEIPT = "/transactions/" + TX


def changed(v, state):
    return {"address": CONTRACT, "topics": [CHANGED, "0x" + "00" * 32],
            "data": f"0x{v:064x}{state:064x}{ACTOR[2:]:0>64}"}


def peer(i):
    return {"groupNodeIDInfo": [{"group": "group0", "nodeIDList": [f"{i+1:0128x}"]}]}


class ChainApi(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, CHAIN_QUERY_MODE="fisco", FISCO_CONTRACT=CONTRACT,
                              FISCO_CHAIN_ID="chain0", FISCO_GROUP_ID="group0",
                              FISCO_CERT_DIR=os.path.abspath("unused"))
        self.env.start()
        self.addCleanup(self.env.stop)
        self.http = TestClient(main.app)
        self.addCleanup(self.http.close)
        self.overrides = patch.dict(main.app.dependency_overrides)
        self.overrides.start()
        self.addCleanup(self.overrides.stop)
        self.login("admin")
        self.offline = set()
        self.info = dict(chainID="chain0", groupID="group0")
        self.receipt = {"transactionHash": TX, "hash": "0x" + "23"*32, "from": ACTOR, "to": "",
                        "contractAddress": CONTRACT, "status": 0, "blockNumber": 1,
                        "input": "sensitive", "logEntries": []}
        self.hashes = [TX]
        rpc = patch.object(Endpoint, "call", autospec=True, side_effect=self.rpc)
        self.calls = rpc.start()
        self.addCleanup(rpc.stop)

    def login(self, role):
        main.app.dependency_overrides[auth.current_user] = lambda: auth.User(
            id="test", username="tester", display_name="tester", role=role, org_id="org", enabled=True)

    def rpc(self, node, method, *params):
        if node.index in self.offline:
            raise ChainError("private diagnostic")
        if method == "getGroupInfo":
            self.assertEqual(params, ("group0",))
            return self.info
        if method == "getTotalTransactionCount":
            self.assertEqual(params, ("group0", ""))
            return dict(blockNumber=2, transactionCount=5)
        if method == "getPeers":
            return dict(peer(node.index), peers=[peer(i) for i in range(4)
                                                 if i not in self.offline and i != node.index])
        if method == "getBlockByNumber":
            number = params[2]
            self.assertEqual(params, ("group0", "", number, False, True))
            return dict(number=hex(number), hash=BLOCK, timestamp=1700000000123,
                        transactions=self.hashes if number == 1 else [])
        if method == "getTransactionReceipt":
            self.assertEqual(params, ("group0", "", TX, False))
            return self.receipt
        self.fail(method)

    def get(self, route, status=200):
        response = self.http.get(BASE + route)
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        data = response.json()
        if status != 200:
            self.assertEqual(set(data), {"code", "message", "request_id"})
            self.assertEqual(response.headers["x-request-id"], data["request_id"])
            self.assertNotIn("private diagnostic", response.text)
        return data

    def test_auth_first(self):
        main.app.dependency_overrides.pop(auth.current_user)
        for path in ("/overview", "/nodes", "/blocks", RECEIPT):
            self.get(path, 401)
        self.login("student")
        self.get("/blocks", 403)
        for role in ("student", "publisher", "reviewer"):
            self.login(role)
            self.get("/nodes", 403)
        self.calls.assert_not_called()

    def test_local_disabled(self):
        os.environ["CHAIN_QUERY_MODE"] = "local"
        for path in ("/overview", "/nodes", "/blocks", RECEIPT):
            self.assertEqual(self.get(path, 503)["code"], "CHAIN_DISABLED")
        self.calls.assert_not_called()

    def test_fail_closed(self):
        self.offline.update(range(4))
        for path in ("/overview", "/nodes", "/blocks", RECEIPT):
            self.assertEqual(self.get(path, 503)["code"], "CHAIN_UNAVAILABLE")
        self.offline.clear()
        self.info["chainID"] = "different"
        self.get("/overview", 503)
        os.environ["FISCO_CONTRACT"] = "invalid"
        self.get("/overview", 503)

    def test_overview(self):
        self.login("student")
        self.assertEqual(self.get("/overview"), dict(ledger="fisco", chain_id="chain0",
                         group_id="group0", height=2, contract=CONTRACT, nodes_online=4, tx_count=5))

    def test_nodes_partial_outage(self):
        self.offline.add(1)
        self.assertEqual(self.get("/overview")["nodes_online"], 3)
        data = self.get("/nodes?size=2")
        self.assertEqual((data["page"], data["size"], data["total"]), (1, 2, 4))
        self.assertEqual(data["items"][0]["peers"], ["node2", "node3"])
        self.assertEqual(data["items"][1], dict(id="node1", org_name="教务处",
                                               online=False, height=-1, peers=[]))
        self.assertEqual(self.get("/nodes?page=2&size=2")["items"][0]["org_name"], "学生处")

    def test_blocks(self):
        self.login("publisher")
        self.hashes = [{"hash": TX}]
        page = self.get("/blocks?size=2")
        self.assertEqual(page["total"], 3)
        self.assertEqual([b["number"] for b in page["items"]], [2, 1])
        self.assertEqual(page["items"][1]["tx_hashes"], [TX])
        self.assertTrue(page["items"][0]["timestamp"].startswith("2023-11-14T22:13:20.123"))
        self.login("reviewer")
        self.assertEqual(self.get("/blocks?number=0")["items"][0]["number"], 0)
        self.assertEqual(self.get("/blocks?number=1&page=2")["items"], [])
        self.assertEqual(self.get("/blocks?number=3")["total"], 0)
        self.assertEqual(self.get("/blocks?page=2&size=2")["items"][0]["number"], 0)

    def test_bad_parameters(self):
        for path in ("/transactions/0x123", "/blocks?number=-1", "/blocks?page=0",
                     "/nodes?size=101", "/nodes?size=0"):
            self.get(path, 422)
        self.calls.assert_not_called()

    def test_receipt(self):
        self.assertEqual(self.get(RECEIPT), dict(hash=TX, actor=ACTOR, block_number=1,
                                               contract=CONTRACT, success=True, events=[]))
        self.receipt.update(to=CONTRACT, contractAddress=ZERO, status="0x10")
        result = self.get(RECEIPT)
        self.assertFalse(result["success"])
        self.assertEqual(result["contract"], CONTRACT)
        self.receipt = None
        self.get(RECEIPT, 404)

    def test_inconsistent_receipt(self):
        for changes in (dict(transactionHash=BLOCK), dict(blockHash=TX), dict(statusOK=False),
                        dict(status=False), dict(blockNumber=0), dict(logEntries=[changed(1, 99)])):
            with self.subTest(changes=changes), patch.dict(self.receipt, changes):
                self.get(RECEIPT, 503)
        self.hashes = []
        self.get(RECEIPT, 503)

    def test_changed_order_and_privacy(self):
        self.receipt.update(to=CONTRACT, contractAddress=ZERO,
                            logEntries=[changed(1, 4), changed(2, 2)])
        result = self.get(RECEIPT)
        self.assertEqual([(e["action"], e["v"]) for e in result["events"]], [("已替换", 1), ("通过", 2)])
        self.assertEqual(result["events"][0]["tx_hash"], TX)
        self.login("student")
        with patch("backend.chain_api.connection") as connect:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = {"events": False, "catalog": False}
            self.get(RECEIPT, 404)
            db.execute.return_value.fetchone.return_value = {"events": True, "catalog": True}
            db.execute.return_value.fetchall.return_value = [
                dict(v=1, actor=ACTOR, state="expired"), dict(v=2, actor=ACTOR, state="active")]
            self.assertNotIn(ACTOR, str(self.get(RECEIPT)))
            db.execute.return_value.fetchall.return_value = [dict(v=2, actor=ACTOR, state="active")]
            self.get(RECEIPT, 404)
        self.receipt["logEntries"] = [changed(3, 1)]
        self.get(RECEIPT, 404)
        self.receipt["logEntries"] = [changed(3, 3)]
        self.get(RECEIPT, 404)
        self.login("admin")
        self.receipt["logEntries"] = [dict(changed(1, 2), address=ACTOR)]
        self.assertEqual(self.get(RECEIPT)["events"], [])

    def test_malformed_chain_response(self):
        self.hashes = ["0xbroken"]
        self.get("/blocks", 503)
        self.hashes = [TX]
        self.receipt["logEntries"] = [dict(changed(1, 2), data="0x")]
        self.get(RECEIPT, 503)

    def test_failed_node_does_not_supply_block(self):
        self.offline.add(0)
        self.assertEqual(self.get("/blocks?number=1")["items"][0]["tx_hashes"], [TX])
        self.assertEqual(self.calls.call_args.args[0].name, "node1")
