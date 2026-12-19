"""在 WSL 中用两个机构的节点独立复核同一笔交易，无需安装 Python 第三方库。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.chain_client import ChainClient, ChainError, Endpoint, hex_value, require


def check(stage, contract, tx_hash, host, chain, group):
    nodes = [Endpoint(i, host, stage) for i in range(4)]
    client = ChainClient(nodes, chain, group, contract)
    tx_hash = hex_value(tx_hash, 32)
    for node in nodes:
        height, count = client.probe(node)
        print(f"{node.org} {node.name} {20200 + node.index} 高度 {height} 交易数 {count}")
    print("B01", json.dumps(client.overview(), ensure_ascii=False))
    topology = client.topology()
    print("B02", json.dumps(topology, ensure_ascii=False))
    for row in topology:
        require(row["online"] and set(row["peers"]) == {n.name for n in nodes} - {row["id"]},
                f"{row['id']} 未确认其余三个节点")
    results = []
    for node in (nodes[0], nodes[2]):
        single = ChainClient([node], chain, group, contract)
        receipt = single.transaction(tx_hash)
        block = single.blocks(receipt["block_number"], 1, 1)["items"]
        require(block and tx_hash in block[0]["tx_hashes"], "未在指定区块内找到该交易")
        require(receipt["contract"] == single.contract, "交易与传入的合约地址不一致")
        print(node.name, "B03", json.dumps(block[0], ensure_ascii=False))
        print(node.name, "B04", json.dumps(receipt, ensure_ascii=False))
        results.append((block, receipt))
    require(results[0] == results[1], "两个机构的区块或交易结果不一致")
    print("两机构回读一致，交易执行" + ("成功" if receipt["success"] else "失败"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path, help="双机构证书预备目录")
    parser.add_argument("contract")
    parser.add_argument("tx_hash")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--chain", default="chain0")
    parser.add_argument("--group", default="group0")
    args = parser.parse_args()
    try:
        check(args.stage.resolve(), args.contract, args.tx_hash, args.host, args.chain, args.group)
    except ChainError as exc:
        raise SystemExit(f"未通过：{exc}") from exc
