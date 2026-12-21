"""执行一轮 4 号的待对账队列。每个账户固定使用服务端指定的签名文件。"""
import argparse
import json
import os
import time
from pathlib import Path

from backend.air import AirClient, Signer
from backend.fisco import RegistryGateway
from backend.ledger import LedgerUnavailable, chain_ledger
from backend.ledger_sync import process_queue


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
        if account.lower() not in clients:
            raise LedgerUnavailable("没有对应的服务端签名账户")
        return clients[account.lower()]

    return RegistryGateway(contract, select)


def run_once(*, readback=None):
    adapter = gateway()

    def authorize(op):
        client = adapter.client_for_account(op["account"])
        if not client.call("publishers" if op["action"] == "register" else "reviewers", op["account"]):
            raise LedgerUnavailable("签名角色与操作不符")

    return process_queue(adapter, readback=readback, authorize=authorize)


def main():
    parser = argparse.ArgumentParser(description="默认处理一轮 processing 队列")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", type=int, metavar="SECONDS", help="每轮结束后等待 1–3600 秒")
    mode.add_argument("--readback", metavar="ID", help="仅复核已尝试提交的一个操作，绝不签发")
    args = parser.parse_args()
    if args.watch is not None and not 1 <= args.watch <= 3600:
        parser.error("轮询间隔必须是 1–3600 秒")
    while True:
        try:
            result = run_once(readback=args.readback)
            if result or not args.watch:
                print(json.dumps(result), flush=True)
        except (LedgerUnavailable, OSError):
            if not args.watch:
                raise
            print("链或签名服务不可用，保留队列等待下一轮", flush=True)
        if not args.watch:
            return
        time.sleep(args.watch)


if __name__ == "__main__":
    main()
