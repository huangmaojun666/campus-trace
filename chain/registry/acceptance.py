"""本机四节点联调。运行真实交易，接口使用临时 PostgreSQL schema。"""
import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import main
from backend.air import AirClient
from backend.chain_client import ChainClient
from backend.database import connection
from backend.fisco import FiscoLedger, document_id
from backend.ledger_sync import reconcile
from backend.proof import verify_proof
from tests.isolation import isolated, sign_in
from tests.registry_sample import sample
from .deploy import account, check_lab, deploy
from .sync import gateway, run_once

RESULT = Path("/evidence/registry.json")
DOCS = "/api/v1/documents"
CHAIN = "/api/v1/chain"


def compare(contract, tx, key, versions):
    """从两个不同 CA 的节点分别读块、交易和当前记录。"""
    pair = {}
    for index in (0, 2):
        client = AirClient(contract, node=index)
        ledger = FiscoLedger(client)
        reader = ChainClient([client.node], client.chain, client.group, contract)
        receipt = reader.transaction(tx)
        block = reader.block(client.node, receipt["block_number"])
        pair[client.node.name] = dict(receipt=receipt, block=block, active=ledger.get_active(key),
                                      owner=ledger.get_owner(key),
                                      records=[ledger.read(key, v) for v in versions])
    assert pair["node0"] == pair["node2"] and pair["node0"]["receipt"]["success"]
    return pair


def permissions(contract):
    # 在独立实验合约上使用双角色测试账户，不修改业务账户。
    admin = FiscoLedger(AirClient(contract, account("admin")))
    dual = AirClient(contract, account("dual"))
    outsider = AirClient(contract, account("outsider"), node=2)
    key = uuid4().hex
    args = (document_id(key), 1, *[bytes([i])*32 for i in range(1, 4)])
    denied = outsider.send("register", *args)
    assert not denied.success and not denied.changes and admin.client.call("latest", args[0]) == 0
    admin.set_roles(dual.signer, True, True)
    try:
        registered = dual.send("register", *args)
        assert registered.success and admin.get_owner(key) == dual.signer
        refused = dual.send("review", args[0], 1, True)
        assert not refused.success and not refused.changes and admin.read(key, 1)["status"] == "pending"
    finally:
        admin.set_roles(dual.signer, False, False)
    reader = ChainClient([dual.node], dual.chain, dual.group, contract)
    return {name: reader.transaction(r.tx_hash) for name, r in (
        ("unauthorized_register", denied), ("dual_register", registered), ("self_review", refused))}


def workflow(http, report):
    headers = {role: sign_in(http, role) for role in ("publisher", "reviewer", "student", "admin")}
    contract = report["registry"]["contract"]

    def request(role, path, method="GET", status=200, **kwargs):
        result = http.request(method, path, headers=headers[role], **kwargs)
        assert result.status_code == status, (method, path, result.status_code, result.text)
        return result.json()

    def confirm(row, action):
        assert row["sync"] == "processing", row
        result = run_once()
        assert list(result.values()) == ["confirmed"], result
        op_id = next(iter(result))
        assert reconcile(op_id, gateway()) == "confirmed"
        with connection() as db:
            op = db.execute("""SELECT doc_id,v,action,tx_hash,block_number,events FROM ledger_operations
                               WHERE id=%s""", (op_id,)).fetchone()
        assert (op["doc_id"], op["v"], op["action"]) == (row["doc_id"], row["v"], action)
        receipt = request("admin", CHAIN + "/transactions/" + op["tx_hash"])
        assert receipt["success"] and receipt["contract"] == contract
        assert receipt["block_number"] == op["block_number"] and len(receipt["events"]) == len(op["events"])
        report["operations"].append(op)
        print(action, row["v"], op["block_number"], op["tx_hash"])
        return op["tx_hash"]

    kb = request("publisher", "/api/v1/knowledge-bases", "POST",
                 json=dict(name="联调库", category="规章", org_id="student-office"))["id"]

    def upload(raw, title):
        row = request("publisher", DOCS, "POST", data=dict(kb_id=kb, title=title),
                      files={"file": ("policy.txt", raw)})
        return row["doc_id"], confirm(row, "register")

    def decide(key, v, action):
        row = request("reviewer", f"{DOCS}/{key}/versions/{v}/review", "POST",
                      json=dict(action=action, comment="隔离验收"))
        return confirm(row, action)

    def ask():
        return request("student", "/api/ask", "POST", json={"question": "学年成绩排名专业前"})["sources"]

    raw = sample()["raw"]
    key, reg = upload(raw, sample()["title"])
    base = DOCS + "/" + key
    v1, v2 = (base + "/versions/" + str(v) for v in (1, 2))
    request("student", v1 + "/verification", status=404)
    request("student", CHAIN + "/transactions/" + reg, status=404)
    report["registration"] = compare(contract, reg, key, [1])
    recovered = AirClient(contract, account("registry-publisher"), node=2).lookup(
        "registration", None, document_id(key), 1, 1)
    assert recovered and recovered.tx_hash == reg
    report["recovered_registration"] = recovered.tx_hash
    decide(key, 1, "approve")
    assert request("student", v1 + "/verification")["eligible"]
    row = request("publisher", base + "/versions", "POST", data=dict(base_v=1),
                  files={"file": ("policy.txt", raw.replace(b"10%", b"8%"))})
    confirm(row, "register")
    assert request("student", v1 + "/verification")["eligible"]
    request("student", v2 + "/verification", status=404)
    before = ask()
    assert before and "10%" in before[0]["text"] and all(hit["v"] == 1 for hit in before)
    tx = decide(key, 2, "approve")
    report["replacement"] = compare(contract, tx, key, [1, 2])
    pair = report["replacement"]["node0"]
    assert [r["status"] for r in pair["records"]] == ["expired", "active"] and pair["active"] == 2
    assert pair["owner"] == report["registry"]["roles"]["publisher"]["account"]
    assert request("publisher", v1 + "/verification")["status"] == "expired"
    request("student", v1 + "/verification", status=404)
    check = request("student", v2 + "/verification")
    assert check["eligible"] and check["ledger"] == "fisco" and check["tx_hash"] == tx
    report["V01"] = check
    after = ask()
    assert after and "8%" in after[0]["text"] and all(hit["v"] == 2 for hit in after)
    report["retrieval"] = {"pending": before[0]["text"], "approved": after[0]["text"]}
    assert request("student", DOCS)["total"] == 1
    assert request("student", "/api/v1/knowledge-bases/" + kb)["document_count"] == 1
    chunks = request("student", v2)["text"].splitlines()
    assert len(chunks) == 3
    report["V02"] = []
    for n, text in enumerate(chunks, 1):
        proof = request("student", f"{v2}/chunks/{n}/proof")
        assert proof["proof_ok"] and proof["root"] == pair["records"][1]["merkle"]
        assert verify_proof(text, proof["path"], proof["root"], chunk=n, count=3)
        assert not verify_proof(text + "变化", proof["path"], proof["root"], chunk=n, count=3)
        report["V02"].append(dict(proof, text=text))
    events = request("student", base + "/events")["items"]
    assert [e["action"] for e in reversed(events)] == ["登记", "通过", "登记", "已替换", "通过"]
    assert all(e["ledger"] == "fisco" and e["actor"] in ("发布员", "审核员") for e in events)
    report["V03"] = events
    with connection() as db:
        assert not db.execute("SELECT 1 FROM version_events WHERE ledger='local'").fetchone()
        assert db.execute("SELECT count(*) AS n FROM version_events").fetchone()["n"] == 5
    for change in (dict(LEDGER_MODE="local"), dict(FISCO_CONTRACT=report["experiment"]["contract"])):
        with patch.dict(os.environ, **change):
            try:
                main.initialize()
            except RuntimeError as exc:
                assert "账本配置不匹配" in str(exc)
            else:
                raise AssertionError("未拒绝混用数据库")
    receipt = request("student", CHAIN + "/transactions/" + tx)
    assert [e["action"] for e in receipt["events"]] == ["已替换", "通过"]
    assert receipt["actor"] == "审核员" and all(e["actor"] == "审核员" for e in receipt["events"])
    report["B04"] = receipt
    report["B03"] = request("admin", CHAIN + "/blocks", params={"number": receipt["block_number"]})["items"][0]
    assert report["B03"]["hash"] == pair["block"]["hash"]

    with connection() as db:
        db.execute("UPDATE docs SET chunks=replace(chunks,'8%%','90%%') WHERE id=%s AND v=2", (key,))
    changed = request("publisher", v2 + "/verification")
    proof = request("publisher", v2 + "/chunks/2/proof")
    assert changed["file_ok"] and changed["reasons"] == ["chunk_mismatch"] and not proof["proof_ok"]
    assert not ask() and not request("student", DOCS)["items"]
    request("student", v2, status=404)
    report["tampering"] = dict(check=changed, proof_ok=proof["proof_ok"], student_sources=[])
    with connection() as db:
        db.execute("UPDATE docs SET chunks=replace(chunks,'90%%','8%%') WHERE id=%s AND v=2", (key,))
    assert request("student", v2 + "/verification")["eligible"]
    with patch.dict(os.environ, FISCO_CERT_DIR="/lab/nonexistent-certs"):
        for path in (v2 + "/verification", v2 + "/chunks/1/proof", DOCS, CHAIN + "/overview"):
            request("student", path, status=503)
        request("student", "/api/ask", "POST", status=503, json={"question": "学年成绩排名专业前"})
        report["missing_cert_status"] = 503

    other, _ = upload(b"first", "废止样例")
    decide(other, 1, "approve")
    row = request("publisher", f"{DOCS}/{other}/versions", "POST", data=dict(base_v=1),
                  files={"file": ("policy.txt", b"second")})
    confirm(row, "register")
    rejection = decide(other, 2, "reject")
    request("student", CHAIN + "/transactions/" + rejection, status=404)
    ledger = FiscoLedger(AirClient(contract))
    assert ledger.get_active(other) == 1 and ledger.read(other, 2)["status"] == "rejected"
    revoke = decide(other, 1, "revoke")
    assert ledger.get_active(other) == 0 and ledger.read(other, 1)["status"] == "revoked"
    report["revocation"] = compare(contract, revoke, other, [1, 2])
    request("student", f"{DOCS}/{other}/versions/1", status=404)
    report["B01"] = request("student", CHAIN + "/overview")
    report["B02"] = request("admin", CHAIN + "/nodes")["items"]
    assert report["B01"]["nodes_online"] == len(report["B02"]) == 4
    assert all(len(n["peers"]) == 3 for n in report["B02"])


def main_test():
    check_lab()
    if not __debug__:
        raise RuntimeError("请启用 Python 断言")
    data = deploy()
    experiment = deploy("experiment")
    report = dict(registry=data, experiment=experiment, operations=[],
                  permissions=permissions(experiment["contract"]))
    with isolated(with_samples=False), patch.dict(
            os.environ, LEDGER_MODE="fisco", FISCO_CONTRACT=data["contract"],
            FISCO_REGISTRY_BLOCK=str(data["block"]), LLM_API_KEY=""):
        with connection() as db:
            for role, info in data["roles"].items():
                db.execute("UPDATE users SET account=%s WHERE id=%s", (info["account"], role))
        with TestClient(main.app) as http:
            workflow(http, report)
    RESULT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print("PASS", RESULT, report["B04"]["hash"])


if __name__ == "__main__":
    main_test()
