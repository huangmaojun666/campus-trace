"""FISCO BCOS 3.x Air 只读查询。标准库实现，可在 WSL 脱离 Web 应用单独验链。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import ssl

# 与 chain/network/prepare_agencies.py 的证书目录及节点归属一致。
AGENCIES = (("AcademicAffairs", "教务处"), ("StudentAffairs", "学生处"))
# 非国密 Registry.sol 事件签名 Keccak-256("Changed(bytes32,uint256,uint8,address)")
CHANGED = "0x164a9f4a2e8e656e0057e750aff6d24776f12f14767e90bfb687ceeeb0cb942c"
ACTIONS = {1: "登记", 2: "通过", 3: "驳回", 4: "已替换", 5: "废止"}
ZERO = "0x" + "0" * 40
MAX_RESPONSE = 8 * 1024 * 1024


class ChainError(Exception):
    """配置、通信或链返回的数据不可信。内部信息只供本机诊断。"""


class MissingReceipt(ChainError):
    pass


def require(ok, message):
    if not ok:
        raise ChainError(message)


def hex_value(value, size):
    require(isinstance(value, str) and len(value) == 2 + size * 2 and re.fullmatch(r"0x[0-9a-fA-F]+", value),
            f"需要 {size} 字节的十六进制值")
    return value.lower()


def integer(value):
    if isinstance(value, str) and re.fullmatch(r"(?:[0-9]{1,20}|0x[0-9a-fA-F]{1,16})", value):
        value = int(value, 16 if value.startswith("0x") else 10)
    require(type(value) is int and 0 <= value < 2**64, "数值字段格式错误")
    return value


def field(obj, key):
    require(isinstance(obj, dict) and key in obj, f"链响应缺少 {key}")
    return obj[key]


def array(value):
    require(isinstance(value, list), "链响应列表格式错误")
    return value


@dataclass(frozen=True)
class Endpoint:
    index: int
    host: str
    directory: Path

    @property
    def name(self):
        return f"node{self.index}"

    @property
    def org(self):
        return AGENCIES[self.index // 2][1]

    def call(self, method, *params):
        agency = self.directory / AGENCIES[self.index // 2][0]
        sdk = agency / "sdk"
        cert = agency / self.name / "conf/ssl.crt"
        conn = None
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            # 节点证书的 CN 是 nodeN，没有 IP SAN。验证 CA，并在发请求前比对完整节点证书。
            ctx.check_hostname = False
            ctx.load_verify_locations(cafile=str(sdk / "ca.crt"))
            ctx.load_cert_chain(sdk / "sdk.crt", sdk / "sdk.key")
            expected = ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))
            conn = HTTPSConnection(self.host, 20200 + self.index, context=ctx, timeout=3)
            conn.connect()
            require(conn.sock.getpeercert(binary_form=True) == expected, f"{self.name} 证书不符")
            body = json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params))
            conn.request("POST", "/", body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            require(response.status == 200, f"{self.name} {method} HTTP {response.status}")
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, "链响应过大")
            data = json.loads(raw)
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            raise ChainError(f"{self.name} {method} 失败 ({type(exc).__name__})") from exc
        finally:
            if conn:
                conn.close()
        require(field(data, "id") == 1 and data.get("jsonrpc") == "2.0", "RPC 响应标识不符")
        if data.get("error") is not None:
            raise ChainError(f"{self.name} {method} RPC 错误 {field(data['error'], 'code')}")
        return field(data, "result")


def group_ids(peer, group):
    ids = []
    for entry in array(field(peer, "groupNodeIDInfo")):
        if field(entry, "group") == group:
            for node_id in array(field(entry, "nodeIDList")):
                require(isinstance(node_id, str) and node_id, "节点 ID 为空")
                ids.append(node_id.removeprefix("0x").lower())
    return ids


def block_data(raw, number):
    require(integer(field(raw, "number")) == number, "区块高度不符")
    try:
        when = datetime.fromtimestamp(integer(field(raw, "timestamp")) / 1000, timezone.utc)
    except (ValueError, OSError, OverflowError) as exc:
        raise ChainError("区块时间无效") from exc
    hashes = []
    for tx in array(field(raw, "transactions")):
        if isinstance(tx, dict):
            tx = tx.get("hash", tx.get("value"))
        hashes.append(hex_value(tx, 32))
    return dict(number=number, hash=hex_value(field(raw, "hash"), 32),
                timestamp=when.isoformat().replace("+00:00", "Z"), tx_hashes=hashes)


def log_address(log):
    # Air 3.17.0 的 logEntries.address 不带 0x，但回执 to 带前缀。
    value = field(log, "address")
    if isinstance(value, str) and len(value) == 40:
        value = "0x" + value
    return hex_value(value, 20)


def changed_events(logs, contract, actor, block, tx_hash):
    events = []
    for log in array(logs):
        topics = array(field(log, "topics"))
        if not topics or hex_value(topics[0], 32) != CHANGED:
            continue
        if log_address(log) != contract:
            continue
        require(len(topics) == 2, "Changed 索引字段数量错误")
        hex_value(topics[1], 32)  # 文档摘要 ID 不通过 B04 对外返回
        data = hex_value(field(log, "data"), 96)[2:]
        version, state = int(data[:64], 16), int(data[64:128], 16)
        require(version > 0 and state in ACTIONS and data[128:] == actor[2:].zfill(64),
                "Changed 事件版本、状态或签名人不符")
        events.append(dict(action=ACTIONS[state], actor=actor, occurred_at=block["timestamp"],
                           v=version, ledger="fisco", tx_hash=tx_hash, block_number=block["number"]))
    return events


class GroupReader:
    """部署前也可通过群组配置校验区块与链标识。"""

    def __init__(self, chain, group):
        self.chain = chain
        self.group = group
        require(chain and group, "缺少链或群组")

    def probe(self, node):
        info = node.call("getGroupInfo", self.group)
        require(field(info, "chainID") == self.chain and field(info, "groupID") == self.group,
                f"{node.name} 链或群组不符")
        stats = node.call("getTotalTransactionCount", self.group, "")
        return integer(field(stats, "blockNumber")), integer(field(stats, "transactionCount"))

    def block(self, node, number):
        data = node.call("getBlockByNumber", self.group, "", number, False, True)
        return block_data(data, number)


class ChainClient(GroupReader):
    def __init__(self, nodes, chain, group, contract):
        super().__init__(chain, group)
        self.nodes = nodes
        self.contract = hex_value(contract, 20)
        require(self.contract != ZERO and chain and group and nodes, "链配置不完整")

    @classmethod
    def configured(cls):
        folder = os.getenv("FISCO_CERT_DIR")
        require(folder and Path(folder).is_absolute(), "缺少 FISCO_CERT_DIR 绝对路径")
        host = os.getenv("FISCO_RPC_HOST", "127.0.0.1")
        return cls([Endpoint(i, host, Path(folder)) for i in range(4)],
                   os.getenv("FISCO_CHAIN_ID", "chain0"), os.getenv("FISCO_GROUP_ID", "group0"),
                   os.getenv("FISCO_CONTRACT", ""))

    def online(self):
        def check(node):
            try:
                return node, self.probe(node)
            except ChainError:
                return node, None

        with ThreadPoolExecutor(max_workers=4) as pool:
            live = {node: result for node, result in pool.map(check, self.nodes) if result is not None}
        require(live, "没有可核验的在线节点")
        return live

    def overview(self):
        live = self.online()
        height, count = max(live.values())
        return dict(ledger="fisco", chain_id=self.chain, group_id=self.group, height=height,
                    contract=self.contract, nodes_online=len(live), tx_count=count)

    def topology(self):
        live = self.online()
        rows, names, neighbors = [], {}, {}
        for node in self.nodes:
            if node in live:
                info = node.call("getPeers")
                for identity in group_ids(info, self.group):
                    require(identity not in names, "节点 ID 重复")
                    names[identity] = node.name
                neighbors[node] = [key for peer in array(field(info, "peers"))
                                   for key in group_ids(peer, self.group)]
        for node in self.nodes:
            # 目标接口要求整数。-1 表示当前无法查询，区别于创世高度 0。
            peers = [names.get(key, key) for key in neighbors.get(node, [])]
            rows.append(dict(id=node.name, org_name=node.org, online=node in live,
                             height=live[node][0] if node in live else -1, peers=sorted(set(peers))))
        return rows

    def blocks(self, number, page, size):
        live = self.online()
        node = max(live, key=lambda n: live[n][0])
        height = live[node][0]
        total = height + 1 if number is None else int(number <= height)
        offset = (page - 1) * size
        heights = (height - i if number is None else number
                   for i in range(offset, min(total, offset + size)))
        return dict(items=[self.block(node, h) for h in heights], total=total, page=page, size=size)

    def transaction(self, tx_hash):
        tx_hash = hex_value(tx_hash, 32)
        live = self.online()
        node = max(live, key=lambda n: live[n][0])
        receipt = node.call("getTransactionReceipt", self.group, "", tx_hash, False)
        if receipt is None or receipt == {}:
            raise MissingReceipt("没有该交易回执")
        require(hex_value(field(receipt, "transactionHash"), 32) == tx_hash, "交易哈希不符")
        number = integer(field(receipt, "blockNumber"))
        block = self.block(node, number)
        require(tx_hash in block["tx_hashes"], "回执不属于指定区块")
        if receipt.get("blockHash"):
            require(hex_value(receipt["blockHash"], 32) == block["hash"], "区块哈希不符")
        actor = hex_value(field(receipt, "from"), 20)
        # 部署回执使用 contractAddress，调用回执的 contractAddress 可能为零地址。
        target = receipt.get("to")
        if target in (None, "", "0x", ZERO):
            target = field(receipt, "contractAddress")
        contract = hex_value(target, 20)
        success = integer(field(receipt, "status")) == 0
        if "statusOK" in receipt:
            require(receipt["statusOK"] is success, "交易状态矛盾")
        events = []
        if success and contract == self.contract:
            logs = receipt.get("logEntries", receipt.get("logs"))
            events = changed_events(logs, contract, actor, block, tx_hash)
        return dict(hash=tx_hash, block_number=number, contract=contract, actor=actor,
                    success=success, events=events)
