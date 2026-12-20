"""执行一轮 4 号的待对账队列。每个账户固定使用服务端指定的签名文件。"""
import os
from pathlib import Path

from backend.air import AirClient, Signer
from backend.database import connection, check_ledger_binding
from backend.fisco import RegistryGateway
from backend.ledger import LedgerUnavailable, chain_ledger
from backend.ledger_sync import reconcile


def gateway():
    if os.getenv("LEDGER_MODE") != "fisco":
        raise LedgerUnavailable("请显式启用 fisco")
    contract = chain_ledger().client.contract
    directory = Path(os.environ["FISCO_KEYS"])
    clients = {}
    for role, node in (("publisher", 2), ("reviewer", 0)):
        signer = Signer(directory / f"registry-{role}.key")
        client = AirClient(contract, signer, node)
        if signer.account in clients or not client.call(role + "s", signer.account):
            raise LedgerUnavailable("发布与审核签名必须独立且已授权")
        clients[signer.account] = client

    def select(account):
        if account not in clients:
            raise LedgerUnavailable("没有对应的服务端签名账户")
        return clients[account]

    return RegistryGateway(contract, select)


def run_once():
    adapter = gateway()
    with connection() as db:
        check_ledger_binding(db)
        rows = db.execute("""SELECT id,account,action FROM ledger_operations
            WHERE mode='fisco' AND sync='processing' ORDER BY created_at""").fetchall()
    results = {}
    for op in rows:
        client = adapter.client_for_account(op["account"])
        if not client.call("publishers" if op["action"] == "register" else "reviewers", op["account"]):
            raise LedgerUnavailable("签名角色与操作不符")
        results[op["id"]] = reconcile(op["id"], adapter)
    return results


if __name__ == "__main__":
    print(run_once())
