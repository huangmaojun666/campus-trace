"""FISCO BCOS Air 3.x 非国密 Registry 客户端。SDK 本地签名，使用节点双向 TLS。"""
import ctypes as C
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from time import sleep

from eth_abi import encode, decode
from eth_abi.exceptions import DecodingError
from eth_hash.auto import keccak

from .chain_client import GroupReader, ChainError, Endpoint, CHANGED, array, field, hex_value, integer, log_address
from .fisco import Changed, Receipt, ZERO, address
from .ledger import LedgerUnavailable


@lru_cache
def sdk():
    lib = C.CDLL(os.environ["FISCO_SDK_LIB"])
    ptr, text = C.c_void_p, C.c_char_p
    for name, args, result in (
        ("create_keypair_by_hex_private_key", [C.c_int, text], ptr),
        ("get_keypair_address", [ptr], ptr),
        ("destroy_keypair", [ptr], None),
        ("c_free", [ptr], None),
        ("create_signed_transaction", [ptr, text, text, text, text, text, C.c_int64,
                                       C.c_int32, C.POINTER(ptr), C.POINTER(ptr)], None),
    ):
        fn = getattr(lib, "bcos_sdk_" + name)
        fn.argtypes, fn.restype = args, result
    return lib


def _text(pointer):
    if not pointer:
        raise LedgerUnavailable("C SDK 返回空值")
    value = C.string_at(pointer).decode("ascii")
    return "0x" + value.removeprefix("0x").lower()


class Signer:
    def __init__(self, key_file):
        self.key_file = Path(key_file)
        self.account = self._use()

    def _use(self, tx=None):
        raw = self.key_file.read_bytes().strip()
        if not re.fullmatch(b"[0-9a-fA-F]{64}", raw):
            raise LedgerUnavailable("签名文件必须为非国密十六进制账户")
        lib = sdk()
        key = lib.bcos_sdk_create_keypair_by_hex_private_key(0, raw)
        if not key:
            raise LedgerUnavailable("无法载入签名账户")
        account, digest, payload = None, C.c_void_p(), C.c_void_p()
        try:
            account = lib.bcos_sdk_get_keypair_address(key)
            actual = address(_text(account))
            if tx is None:
                return actual
            if actual != self.account:
                raise LedgerUnavailable("签名账户已变化")
            group, chain, target, data, limit = tx
            lib.bcos_sdk_create_signed_transaction(
                key, group.encode(), chain.encode(), target.encode(), data.encode(), b"",
                limit, 0, C.byref(digest), C.byref(payload))
            return hex_value(_text(digest), 32), _text(payload)
        finally:
            for pointer in (account, digest, payload):
                if pointer:
                    lib.bcos_sdk_c_free(pointer)
            lib.bcos_sdk_destroy_keypair(key)

    def sign(self, group, chain, target, data, limit):
        return self._use((group, chain, target, data, limit))


@lru_cache
def functions():
    path = Path(os.getenv("REGISTRY_ABI", "build/contracts_Registry_sol_Registry.abi"))
    return {item["name"]: item for item in json.loads(path.read_text()) if item["type"] == "function"}


def calldata(method, args):
    spec = functions()[method]
    types = [p["type"] for p in spec["inputs"]]
    selector = keccak((method+"("+",".join(types)+")").encode())[:4]
    return "0x" + (selector + encode(types, args)).hex()


def chain_rpc(fn):
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ChainError as exc:
            raise LedgerUnavailable("链响应或连接异常") from ConnectionError(str(exc))
        except (OSError, ValueError, TypeError, DecodingError) as exc:
            raise LedgerUnavailable("无法校验链数据") from exc
    return checked


class AirClient:
    def __init__(self, contract, signer=None, node=0):
        self.contract = address(contract)
        self.key = signer
        self.signer = signer.account if signer else None
        self.node = Endpoint(node, os.getenv("FISCO_RPC_HOST", "127.0.0.1"),
                             Path(os.environ["FISCO_CERT_DIR"]))
        self.group = os.getenv("FISCO_GROUP_ID", "group0")
        self.chain = os.getenv("FISCO_CHAIN_ID", "chain0")
        self.reader = GroupReader(self.chain, self.group)

    def rpc(self, method, *args):
        return self.node.call(method, self.group, "", *args)

    @chain_rpc
    def call(self, method, *args):
        self.reader.probe(self.node)
        result = self.rpc("call", self.contract, calldata(method, args))
        if integer(field(result, "status")) != 0:
            raise LedgerUnavailable("合约查询失败")
        outputs = [p["type"] for p in functions()[method]["outputs"]]
        # Registry 的只读方法均返回定长 ABI 字段。
        values = decode(outputs, bytes.fromhex(hex_value(field(result, "output"), 32 * len(outputs))[2:]))
        return values[0] if len(values) == 1 else values

    @chain_rpc
    def submit(self, data, deploy=False):
        if not self.key:
            raise LedgerUnavailable("只读客户端不能签名")
        height, _ = self.reader.probe(self.node)
        tx, signed = self.key.sign(self.group, self.chain, "" if deploy else self.contract,
                                   data, height + 500)
        result = self.rpc("sendTransaction", signed, False)
        if hex_value(field(result, "transactionHash"), 32) != tx:
            raise LedgerUnavailable("返回的交易与签名哈希不一致")
        return tx

    @chain_rpc
    def read_receipt(self, tx):
        raw = self.rpc("getTransactionReceipt", tx, False)
        if raw is None or raw == {}:
            return None
        if (hex_value(field(raw, "transactionHash"), 32) != tx
                or address(field(raw, "from")) != self.signer):
            raise LedgerUnavailable("交易或签名人不符")
        number = integer(field(raw, "blockNumber"))
        block = self.reader.block(self.node, number)
        if tx not in block["tx_hashes"] or (raw.get("blockHash") and raw["blockHash"] != block["hash"]):
            raise LedgerUnavailable("交易回执与区块不一致")
        target = raw.get("to")
        if target in (None, "", "0x", ZERO):
            target = field(raw, "contractAddress")
        target = address(target)
        success = integer(field(raw, "status")) == 0
        if "statusOK" in raw and raw["statusOK"] is not success:
            raise LedgerUnavailable("交易状态矛盾")
        changes = []
        for log in array(raw.get("logEntries", raw.get("logs"))):
            topics = array(field(log, "topics"))
            if log_address(log) != target or not topics or hex_value(topics[0], 32) != CHANGED:
                continue
            if len(topics) != 2:
                raise LedgerUnavailable("Changed 索引不完整")
            version, state, actor = decode(["uint256", "uint8", "address"],
                                           bytes.fromhex(hex_value(field(log, "data"), 96)[2:]))
            changes.append(Changed(bytes.fromhex(hex_value(topics[1], 32)[2:]), version, state, actor))
        return Receipt(success, tx, number, target, tuple(changes), block["timestamp"])

    def confirmed(self, tx):
        for _ in range(20):
            receipt = self.read_receipt(tx)
            if receipt:
                return receipt
            sleep(0.25)
        raise TimeoutError("等待确认超时，禁止自动重发")

    def send(self, method, *args):
        return self.confirmed(self.submit(calldata(method, args)))

    @chain_rpc
    def lookup(self, operation_id, tx_hash, doc, version, state):
        height, _ = self.reader.probe(self.node)
        if tx_hash:
            return self.read_receipt(tx_hash)
        # 超时未拿到哈希时仅回读。查找本合约唯一的状态变更，不补发交易。
        first = int(os.getenv("FISCO_REGISTRY_BLOCK", "1"))
        if height - first > 2000:
            raise LedgerUnavailable("回读区间超限，请核对部署高度和交易哈希")
        matches = []
        for number in range(first, height+1):
            for tx in self.reader.block(self.node, number)["tx_hashes"]:
                raw = self.rpc("getTransactionReceipt", tx, False)
                if (raw and address(field(raw, "from")) == self.signer
                        and field(raw, "to") and address(raw["to"]) == self.contract):
                    receipt = self.read_receipt(tx)
                    if receipt and receipt.success and Changed(doc, version, state, self.signer) in receipt.changes:
                        matches.append(receipt)
        if len(matches) > 1:
            raise LedgerUnavailable("存在多笔候选回执")
        return matches[0] if matches else None
