"""C 组专用 Docker 卷。prepare 首次写入三段样例，verify 只读复查。"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from time import sleep

import psycopg

from backend.air import AirClient, Signer
from backend.chain_client import ChainClient, ChainError, Endpoint, GroupReader
from backend.checks import verify_version
from backend.fisco import FiscoLedger, document_id
from backend.proof import verify_proof
from chain.registry.deploy import BUILD, KEYS, check_lab, deploy
from tests.registry_sample import sample, vector

STATE = Path("/lab/c-sample.json")
OUT = Path("/evidence")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def wait_for_network():
    # Compose 的健康检查只证明 RPC 已响应。首次写入前还要等双机构互联稳定。
    nodes = [Endpoint(i, "127.0.0.1", Path("/lab/tls")) for i in range(4)]
    stable = 0
    for _ in range(30):
        try:
            connected = all(len(node.call("getPeers")["peers"]) == 3 for node in nodes)
        except (ChainError, KeyError):
            connected = False
        stable = stable + 1 if connected else 0
        if stable >= 4:
            return
        sleep(1)
    raise RuntimeError("四节点未建立稳定连接")


def prepare():
    if not Path("/lab/experiment.json").exists():
        node = Endpoint(0, "127.0.0.1", Path("/lab/tls"))
        require(GroupReader("chain0", "group0").probe(node) == (0, 0),
                "非空链缺少部署记录，请核对已有交易，禁止重复部署")
    data = deploy("experiment")
    contract = data["contract"]
    row = sample()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"contract": contract}
    require(state["contract"] == contract, "样例与实验合约不一致")
    for role, node in (("publisher", 2), ("reviewer", 0)):
        if role in state:
            continue
        signer = Signer(KEYS / f"experiment-{role}.key")
        require(signer.account == data["roles"][role]["account"], "签名账户不匹配")
        ledger = FiscoLedger(AirClient(contract, signer, node))
        if role == "publisher":
            require(ledger.client.call("latest", document_id(row["id"])) == 0,
                    "样例已存在但缺失登记回执，请人工对账")
            receipt = ledger.register(row)
        else:
            require(ledger.read(row["id"], 1)["status"] == "pending", "样例非待审，请人工对账")
            receipt = ledger.review(row["id"], 1, "active", role)
        state[role] = receipt.tx_hash
        temp = STATE.with_suffix(".tmp")
        temp.write_text(json.dumps(state))
        temp.replace(STATE)


def read_node(index, data, state, row):
    contract = data["contract"]
    client = AirClient(contract, node=index)
    reader = ChainClient([client.node], client.chain, client.group, contract)
    ledger = FiscoLedger(client)
    roles = data["roles"]
    require(client.call("admin") == data["admin"], "管理员不一致")
    creation = client.rpc("getTransaction", data["deployment"], False)
    require(creation["input"].removeprefix("0x").lower() == BUILD.with_suffix(".bin").read_text().strip().lower(),
            "链上部署字节码不一致")
    transactions = {}
    for role, action in (("publisher", "登记"), ("reviewer", "通过")):
        account = roles[role]["account"]
        require(client.call("publishers", account) == (role == "publisher")
                and client.call("reviewers", account) == (role == "reviewer"), "角色授权不符")
        tx = reader.transaction(state[role])
        require(tx["success"] and tx["contract"] == contract and tx["actor"] == account
                and [(e["action"], e["v"]) for e in tx["events"]] == [(action, 1)], "业务回执不符")
        raw = client.rpc("getTransactionReceipt", state[role], False)
        logs = raw.get("logEntries", raw.get("logs"))
        require(len(logs) == 1 and logs[0]["topics"][1].lower() == "0x" + document_id(row["id"]).hex(),
                "交易不属于三段样例")
        transactions[role] = tx
    for name, tx_hash, height in [
        ("deploy", data["deployment"], data["block"]),
        *[(role + "_grant", info["tx"], info["block"]) for role, info in roles.items()],
    ]:
        tx = reader.transaction(tx_hash)
        require(tx["success"] and tx["contract"] == contract and tx["actor"] == data["admin"]
                and tx["block_number"] == height, "部署或授权交易不匹配")
        transactions[name] = tx
    for tx in transactions.values():
        tx["block_hash"] = reader.block(client.node, tx["block_number"])["hash"]
    record = ledger.read(row["id"], 1)
    require(record["reviewer"] == roles["reviewer"]["account"], "审核账户不符")
    checks = {}
    for name, change, reasons in [
        ("normal", {}, []),
        ("file", {"raw": row["raw"] + b"!"}, ["file_mismatch"]),
        ("chunk", {"chunks": '["changed"]'}, ["chunk_mismatch"]),
    ]:
        result = verify_version({**row, **change}, ledger)
        require(result["ledger"] == "fisco" and result["reasons"] == reasons
                and result["eligible"] == (not reasons), "核验结果异常")
        checks[name] = dict(eligible=result["eligible"], reasons=result["reasons"])
    return dict(transactions=transactions, record=record, checks=checks)


def check_retrieval(row, evidence):
    """把已核对的回执投影到临时实验库，走与问答一致的核验入口。"""
    from backend.main import verify_source
    from backend.retrieval import select, versions
    from experiments.core import KB_ID, _temporary_schema, _work_connection

    r = evidence["record"]
    tx = evidence["transactions"]["reviewer"]
    with _temporary_schema() as schema, _work_connection(schema) as db:
        db.execute("UPDATE orgs SET name=%s WHERE id='experiment-org'", (row["org"],))
        db.execute("UPDATE users SET username=%s,account=%s WHERE id='experiment-publisher'",
                   (row["author"], row["issuer_account"]))
        db.execute("UPDATE users SET account=%s WHERE id='experiment-reviewer'", (tx["actor"],))
        db.execute("INSERT INTO documents(id,org_id,kb_id) VALUES(%s,'experiment-org',%s)", (row["id"], KB_ID))
        db.execute("""INSERT INTO docs(id,v,title,org,author,raw,chunks,org_id,author_id,tx_hash)
                      VALUES(%s,1,%s,%s,%s,%s,%s,'experiment-org','experiment-publisher',%s)""",
                   tuple(row[k] for k in ("id", "title", "org", "author", "raw", "chunks", "tx_hash")))
        db.execute("""INSERT INTO registry(id,v,file_hash,merkle,meta_hash,status,reviewer)
                      VALUES(%s,1,%s,%s,%s,'active',%s)""",
                   (r["id"], r["file_hash"], r["merkle"], r["meta_hash"], r["reviewer"]))
        rows = versions(db, [KB_ID])
        require(verify_source(db, rows[0])["reasons"] == ["missing_approval_receipt"], "缺少审批回执仍被引用")
        db.execute("""INSERT INTO ledger_operations(id,doc_id,v,action,actor_id,account,comment,mode,sync,
                          attempted,tx_hash,block_number,contract_address)
                      VALUES('sample',%s,1,'approve','experiment-reviewer',%s,'','fisco','confirmed',
                          true,%s,%s,%s)""", (r["id"], tx["actor"], tx["hash"], tx["block_number"], tx["contract"]))
        db.execute("""INSERT INTO version_events(id,v,state,actor,occurred_at,ledger,tx_hash,block_number,contract)
                      VALUES(%s,1,'active',%s,%s,'fisco',%s,%s,%s)""",
                   (r["id"], tx["actor"], tx["events"][0]["occurred_at"], tx["hash"], tx["block_number"], tx["contract"]))
        _, hits, _, _ = select(db, rows, "学年成绩排名专业前", group="chain", experiment=True, verifier=verify_source)
        require(hits and all(h["verified"] and h["ledger"] == "fisco" and h["tx_hash"] == tx["hash"]
                             for h in hits), "检索未返回已核验的审批引用")
        return dict(missing_receipt_rejected=True, sources=hits)


def verify(smoke=False):
    data = json.loads(Path("/lab/experiment.json").read_text())
    state = json.loads(STATE.read_text())
    require(data["contract"] == state["contract"], "合约不一致")
    for ext in ("abi", "bin"):
        require(sha256(BUILD.with_suffix("." + ext).read_bytes()).hexdigest() == data["sha256"][ext],
                "合约产物与部署记录不同")
    env = dict(LEDGER_MODE="fisco", FISCO_CONTRACT=data["contract"], FISCO_REGISTRY_BLOCK=str(data["block"]))
    os.environ.update(env)
    chain = ChainClient.configured()
    nodes = chain.topology()
    names = {f"node{i}" for i in range(4)}
    require(all(n["online"] and set(n["peers"]) == names - {n["id"]} for n in nodes)
            and len({n["height"] for n in nodes}) == 1, "节点尚未全互联或高度不一致")
    row = dict(sample(), issuer_account=data["roles"]["publisher"]["account"],
               kb_enabled=True, sync="confirmed", tx_hash=state["reviewer"])
    pair = {f"node{i}": read_node(i, data, state, row) for i in (0, 2)}
    require(pair["node0"] == pair["node2"], "两机构回读不同")
    root = pair["node0"]["record"]["merkle"]
    proofs = vector()["proofs"]
    require(len(proofs) == 3, "样例不是三段")
    for i, proof in enumerate(proofs, 1):
        require(proof["chunk"] == i and verify_proof(proof["text"], proof["path"], root, chunk=i, count=3)
                and not verify_proof(proof["text"] + "!", proof["path"], root, chunk=i, count=3),
                "片段证明核验异常")
    with psycopg.connect(connect_timeout=5) as db:
        pg, vector_version = db.execute(
            "SELECT current_setting('server_version'), default_version FROM pg_available_extensions WHERE name='vector'"
        ).fetchone()
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(), overview=chain.overview(),
                  nodes=nodes, deployment=data, readback=pair, proofs=proofs,
                  postgres=pg, pgvector_available=vector_version)
    if smoke:
        report["retrieval"] = check_retrieval(row, pair["node0"])
    path = OUT / ("chain-check.json" if smoke else "chain-recheck.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    (OUT / "chain.env").write_text("".join(f"{k}={v}\n" for k, v in env.items()))
    print("PASS", data["contract"], "height", nodes[0]["height"], "node0=node2, proofs=3")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "verify"])
    args = parser.parse_args()
    check_lab()
    require(os.getenv("M2_EXPERIMENT") == "1", "请使用独立 C 组 Compose 项目")
    wait_for_network()
    if args.action == "prepare":
        prepare()
    verify(smoke=args.action == "prepare")
