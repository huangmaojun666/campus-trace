"""Registry 合约业务适配层。SDK 负责签名、网络、ABI 编解码和回执规范化。"""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import re
from typing import Protocol

from .ledger import commitment, LedgerUnavailable, MissingRecord

STATES = ("missing", "pending", "active", "rejected", "expired", "revoked")
ZERO = "0x" + "0" * 40


def document_id(key: str) -> bytes:
    return sha256(key.encode("utf-8")).digest()


@dataclass(frozen=True)
class Changed:
    id: bytes
    version: int
    state: int
    actor: str


@dataclass(frozen=True)
class Receipt:
    success: bool
    tx_hash: str
    block_number: int
    contract: str
    changes: tuple[Changed, ...]


class RegistryClient(Protocol):
    """实例绑定单个合约和服务端签名账户。调用失败时抛 LedgerUnavailable。"""
    contract: str
    signer: str

    def call(self, method: str, *args): ...
    def send(self, method: str, *args) -> Receipt: ...


def save_events(db, key: str, receipt: Receipt, occurred_at: datetime):
    """4 号在同步 registry 的事务内写入已核验的 Changed。时间取自确认区块。"""
    if not receipt.success or not receipt.changes or occurred_at.utcoffset() is None:
        raise LedgerUnavailable("缺少确认事件或区块时间")
    for event in receipt.changes:
        if event.id != document_id(key) or not 1 <= event.state < len(STATES):
            raise LedgerUnavailable("无法匹配文档与事件")
        saved = db.execute("""
            INSERT INTO version_events(id,v,state,actor,occurred_at,ledger,tx_hash,block_number,contract)
            VALUES(%s,%s,%s,%s,%s,'fisco',%s,%s,%s)
            ON CONFLICT(id,v,state,ledger) DO UPDATE SET tx_hash=EXCLUDED.tx_hash
            WHERE version_events.tx_hash=EXCLUDED.tx_hash AND version_events.contract=EXCLUDED.contract
              AND version_events.actor=EXCLUDED.actor AND version_events.block_number=EXCLUDED.block_number
            RETURNING seq""", (key, event.version, STATES[event.state], event.actor, occurred_at,
                               receipt.tx_hash, receipt.block_number, receipt.contract)).fetchone()
        if not saved:
            raise LedgerUnavailable("同一版本状态存在不同回执，请对账")


def address(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise LedgerUnavailable("链上地址格式不正确")
    return value.lower()


def digest_hex(value):
    if not isinstance(value, bytes) or len(value) != 32:
        raise LedgerUnavailable("未收到 bytes32 摘要")
    return value.hex()


class FiscoLedger:
    mode = "FISCO BCOS"
    kind = "fisco"

    def __init__(self, client: RegistryClient):
        self.client = client

    def _call(self, method, *args):
        try:
            return self.client.call(method, *args)
        except OSError as exc:
            raise LedgerUnavailable("合约读取失败") from exc

    def _send(self, method, *args):
        try:
            receipt = self.client.send(method, *args)
        except OSError as exc:
            raise LedgerUnavailable("未确认交易，请先对账") from exc
        if (not isinstance(receipt, Receipt) or receipt.success is not True
                or address(receipt.contract) != address(self.client.contract)
                or not isinstance(receipt.tx_hash, str)
                or not re.fullmatch(r"0x[0-9a-fA-F]{64}", receipt.tx_hash)
                or type(receipt.block_number) is not int or receipt.block_number < 0):
            raise LedgerUnavailable("未取得已确认的合约交易回执")
        return receipt

    def set_roles(self, account, publish, review):
        address(account)
        receipt = self._send("setRoles", account, publish, review)
        if (self._call("publishers", account) is not publish
                or self._call("reviewers", account) is not review):
            raise LedgerUnavailable("授权回读不一致")
        return receipt

    def _change(self, method, key, v, state, *args):
        doc = document_id(key)
        expected = []
        if state == 2:
            old = self.get_active(key)
            if old:
                expected.append((old, 4))
        expected.append((v, state))
        receipt = self._send(method, doc, v, *args)
        if (not isinstance(receipt.changes, tuple)
                or not all(isinstance(e, Changed) for e in receipt.changes)
                or [(e.version, e.state) for e in receipt.changes] != expected
                or any(e.id != doc or address(e.actor) != address(self.client.signer)
                       for e in receipt.changes)):
            raise LedgerUnavailable("Changed 事件与本次操作不符，请对账")
        return receipt

    def register(self, row):
        values = tuple(bytes.fromhex(h) for h in commitment(row))
        return self._change("register", row["id"], row["v"], 1, *values)

    def review(self, key, v, action, actor):
        # actor 是应用层审计名称，签名账户由服务端在构造 client 时选定。
        if action == "revoked":
            return self._change("revoke", key, v, 5)
        if action not in ("active", "rejected"):
            raise ValueError("不支持的审核动作")
        approve = action == "active"
        return self._change("review", key, v, 2 if approve else 3, approve)

    def get_active(self, key):
        value = self._call("active", document_id(key))
        if type(value) is not int or value < 0:
            raise LedgerUnavailable("无效的生效版本")
        return value

    def get_owner(self, key):
        return self._call("owner", document_id(key))

    def read(self, key, v):
        values = self._call("records", document_id(key), v)
        if not isinstance(values, (list, tuple)) or len(values) != 5:
            raise LedgerUnavailable("合约记录不完整")
        file_hash, merkle, meta_hash, state, reviewer = values
        if type(state) is not int or not 0 <= state < len(STATES):
            raise LedgerUnavailable("合约状态未知")
        if state == 0:
            raise MissingRecord("版本未登记")
        if (state == 2) != (self.get_active(key) == v):
            raise LedgerUnavailable("当前生效版本与记录不一致")
        return dict(id=key, v=v, file_hash=digest_hex(file_hash), merkle=digest_hex(merkle),
                    meta_hash=digest_hex(meta_hash), status=STATES[state],
                    reviewer=None if address(reviewer) == ZERO else reviewer)

    def identities(self, row, record):
        # 由 4 号从机构绑定关系提供 issuer_account，不能由前端指定。
        owner = self.get_owner(row["id"])
        expected = row.get("issuer_account")
        issuer = bool(expected and address(owner) != ZERO and address(owner) == address(expected)
                      and self._call("publishers", owner) is True)
        reviewer = record["reviewer"]
        approved = bool(reviewer and address(reviewer) != address(owner)
                        and self._call("reviewers", reviewer) is True)
        return issuer, approved
