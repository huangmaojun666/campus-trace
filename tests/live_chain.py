"""仅由联调命令显式运行，使用 app 容器内的证书、数据库和 HTTP 服务。"""
import argparse
from getpass import getpass
import os
import sys

import httpx

from backend.chain_client import ChainClient, ChainError, hex_value, require


def probe(tx_hash):
    chain = ChainClient.configured()
    for node in chain.nodes:
        height, count = chain.probe(node)
        print(f"{node.name} {node.org} 高度 {height}，交易数 {count}")
    receipt = chain.transaction(tx_hash)
    require(receipt["contract"] == chain.contract and receipt["success"],
            "指定交易未成功，或回执合约与 FISCO_CONTRACT 不匹配")


def admin_password():
    from backend.database import connection, initialize

    require(sys.stdin.isatty(), "请直接在交互式 Ubuntu 终端运行，避免密码回显")
    with connection() as db:
        exists = db.execute("SELECT 1 FROM users WHERE username='admin'").fetchone()
    if exists:
        return getpass("请输入已有的 admin 密码（不回显）：")
    password = getpass("当前库没有 admin，请为新账号设置密码（不回显）：")
    require(8 <= len(password) <= 256, "新密码请使用 8 至 256 个字符")
    require(password == getpass("请再次输入新密码："), "两次输入不一致，尚未创建账号")
    # 仅在这个短时进程中调用项目原有的首次初始化逻辑。已有账号永不改密。
    os.environ["INITIAL_ADMIN_PASSWORD"] = password
    try:
        initialize()
    finally:
        os.environ.pop("INITIAL_ADMIN_PASSWORD", None)
    return password


def verify(client, tx_hash, contract):
    def read(path):
        response = client.get("/api/v1/chain/" + path)
        if response.status_code != 200:
            raise ChainError(f"{path} 返回 HTTP {response.status_code}，"
                             f"请求编号 {response.headers.get('x-request-id', '未知')}")
        return response.json()

    network = read("overview")
    require(network["ledger"] == "fisco" and network["contract"] == contract
            and network["nodes_online"] == 4, "概览不是预期的四节点真实链")
    print(f"B01 {network['chain_id']}/{network['group_id']} 高度 {network['height']}，"
          f"交易 {network['tx_count']}，在线节点 {network['nodes_online']}")
    nodes = read("nodes?page=1&size=20")
    expected = {f"node{i}" for i in range(4)}
    require(nodes["total"] == 4 and {n["id"] for n in nodes["items"]} == expected,
            "节点列表不全")
    for node in nodes["items"]:
        require(node["online"] and set(node["peers"]) == expected - {node["id"]},
                f"{node['id']} 未确认全互联")
        print(f"B02 {node['org_name']} {node['id']} 高度 {node['height']}，连接 {len(node['peers'])}")
    # 复现管理端初次进入链浏览器的分页请求，覆盖高度为 0 的创世块。
    recent = read("blocks?page=1&size=10")
    require(recent["items"] and recent["items"][0]["number"] == recent["total"] - 1,
            "最新区块分页结果不正确")
    receipt = read("transactions/" + tx_hash)
    require(receipt["success"] and receipt["contract"] == contract and receipt["hash"] == tx_hash,
            "回执状态、合约或交易哈希不匹配")
    number = receipt["block_number"]
    blocks = read(f"blocks?number={number}&page=1&size=10")
    require(blocks["total"] == 1 and len(blocks["items"]) == 1
            and blocks["items"][0]["number"] == number
            and tx_hash in blocks["items"][0]["tx_hashes"], "交易与区块不匹配")
    print(f"B03 区块 #{number} {blocks['items'][0]['hash']}")
    print(f"B04 交易成功 {tx_hash}，合约 {contract}，版本事件 {len(receipt['events'])} 条")


def check_http(tx_hash, contract):
    chain = ChainClient.configured()
    require(chain.contract == contract, "运行中容器配置的合约与指定地址不符，请重新启动应用")
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=20, trust_env=False) as client:
        home = client.get("/")
        require(home.status_code == 200 and "text/html" in home.headers.get("content-type", ""),
                "未找到 Vue 首页，请检查镜像构建")
        require(client.get("/api/v1/chain/overview").status_code == 401,
                "未登录时 B01 未返回 401")
        login = client.post("/api/v1/auth/login", json={"username": "admin", "password": admin_password()})
        require(login.status_code == 200, f"admin 登录失败 HTTP {login.status_code}，请检查密码或账号状态")
        client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
        try:
            require(login.json()["user"]["role"] == "admin", "账号缺少管理员权限")
            verify(client, tx_hash, chain.contract)
        finally:
            require(client.post("/api/v1/auth/logout").status_code == 200, "联调会话未能正常退出")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tx_hash")
    parser.add_argument("--contract", help="当前应用应连接的合约地址")
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    if not args.probe and not args.contract:
        parser.error("HTTP 验证需要 --contract")
    try:
        tx_hash = hex_value(args.tx_hash, 32)
        if args.probe:
            probe(tx_hash)
        else:
            check_http(tx_hash, hex_value(args.contract, 20))
    except (ChainError, httpx.HTTPError, KeyError, ValueError) as exc:
        raise SystemExit(f"联调检查失败：{exc}") from exc
