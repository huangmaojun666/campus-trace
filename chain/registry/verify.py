"""只读复查本机已有验收记录，无须恢复临时业务库或读取签名账户。"""
import json
from pathlib import Path
import sys

from backend.air import AirClient
from backend.chain_client import ChainClient
from backend.fisco import FiscoLedger
from backend.proof import verify_proof


def verify(path):
    if not __debug__:
        raise RuntimeError("请启用 Python 断言")
    data = json.loads(path.read_text(encoding="utf8"))
    contract = data["registry"]["contract"]
    for index in (0, 2):
        client = AirClient(contract, node=index)
        ledger = FiscoLedger(client)
        reader = ChainClient([client.node], client.chain, client.group, contract)
        for label in ("registry", "experiment"):
            deployment = data[label]
            tx = reader.transaction(deployment["deployment"])
            assert tx["success"] and tx["contract"] == deployment["contract"]
            assert tx["block_number"] == deployment["block"] and tx["actor"] == deployment["admin"]
        for op in data["operations"]:
            receipt = reader.transaction(op["tx_hash"])
            assert receipt["block_number"] == op["block_number"] and receipt["success"]
            assert receipt["contract"] == contract
            assert len(receipt["events"]) == len(op["events"])
        for name in ("registration", "replacement", "revocation"):
            expected = data[name][client.node.name]
            block, receipt = expected["block"], expected["receipt"]
            assert reader.block(client.node, block["number"]) == block
            assert reader.transaction(receipt["hash"]) == receipt
            # 首次登记时的待审状态已随审批变化，回查最终状态。
            if name != "registration":
                for record in expected["records"]:
                    key = record["id"]
                    assert ledger.read(key, record["v"]) == record
                    assert ledger.get_active(key) == expected["active"]
                    assert ledger.get_owner(key) == expected["owner"]
        for proof in data["V02"]:
            root = ledger.read(proof["doc_id"], proof["v"])["merkle"]
            assert root == proof["root"]
            assert verify_proof(proof["text"], proof["path"], root, chunk=proof["chunk"], count=3)
        experiment = ChainClient([client.node], client.chain, client.group, data["experiment"]["contract"])
        for receipt in data["permissions"].values():
            assert experiment.transaction(receipt["hash"]) == receipt
        print(client.node.name, "PASS", data["B04"]["hash"])


if __name__ == "__main__":
    verify(Path(sys.argv[1] if len(sys.argv) > 1 else "/evidence/registry.json"))
