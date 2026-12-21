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
    timestamp: str | None = None


class RegistryClient(Protocol):
    """实例绑定单个合约和服务端签名账户。调用失败时抛 LedgerUnavailable。"""
    contract: str
    signer: str

    def call(self, method: str, *args): ...
    def send(self, method: str, *args) -> Receipt: ...

    def lookup(self, operation_id: str, tx_hash: str | None, doc: bytes,
               version: int, state: int) -> Receipt | None:
        """在绑定的链和群组独立查询。无哈希时按事件与签名账户定位，未确认返回 None。"""
        ...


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


class RevertedTransaction(LedgerUnavailable):
    def __init__(self, tx_hash):
        super().__init__("链上交易执行失败")
        self.tx_hash = tx_hash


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
        return self.validate_receipt(receipt)

    def validate_receipt(self, receipt):
        if (not isinstance(receipt, Receipt)
                or address(receipt.contract) != address(self.client.contract)
                or not isinstance(receipt.tx_hash, str)
                or not re.fullmatch(r"0x[0-9a-fA-F]{64}", receipt.tx_hash)
                or type(receipt.block_number) is not int or receipt.block_number < 0):
            raise LedgerUnavailable("未取得已确认的合约交易回执")
        if receipt.success is False:
            raise RevertedTransaction(receipt.tx_hash)
        if receipt.success is not True:
            raise LedgerUnavailable("回执状态无效")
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


@dataclass(frozen=True)
class Confirmation:
    """与 4 号 ledger_sync.Receipt 的字段一致，允许双方分支分别运行。"""
    tx_hash: str
    block_number: int
    contract_address: str
    account: str
    events: tuple[tuple[str, int, str], ...]
    hashes: tuple[str, str, str]
    active_v: int
    owner: str
    success: bool
    verified_receipt: Receipt | None = None


class RegistryGateway:
    """4 号 reconcile 的 submit/readback 接口。每次回读都查询链端。"""
    targets = {"register": 1, "approve": 2, "reject": 3, "revoke": 5}

    def __init__(self, contract_address, client_for_account):
        address(contract_address)
        self.contract_address = contract_address
        self.client_for_account = client_for_account

    def _ledger(self, cmd):
        client = self.client_for_account(cmd.account)
        if (address(client.signer) != address(cmd.account)
                or address(client.contract) != address(self.contract_address)):
            raise LedgerUnavailable("签名账户或合约不一致")
        return FiscoLedger(client)

    def submit(self, command):
        ledger = self._ledger(command)
        key, v = command.doc_id, command.v
        try:
            if command.action == "register":
                hashes = tuple(bytes.fromhex(h) for h in command.hashes)
                if len(hashes) != 3 or any(len(h) != 32 for h in hashes):
                    raise ValueError("登记需要三项 bytes32 摘要")
                return ledger._change("register", key, v, 1, *hashes).tx_hash
            state = self.targets[command.action]
            return ledger.review(key, v, STATES[state], command.account).tx_hash
        except RevertedTransaction as exc:
            # 可明确定位失败交易，保留哈希供独立回读后标记 failed。
            return exc.tx_hash
        except LedgerUnavailable as exc:
            if isinstance(exc.__cause__, OSError):
                raise ConnectionError("提交结果未知，后续只回读") from exc
            raise

    def readback(self, command, tx_hash):
        """无回执保持 processing，确认不一致按 4 号约定转 failed，网络故障可再查。"""
        try:
            return self._readback(command, tx_hash)
        except (LedgerUnavailable, MissingRecord) as exc:
            if isinstance(exc.__cause__, OSError):
                raise ConnectionError("读取链记录失败") from exc
            return Confirmation(tx_hash or "", -1, self.contract_address, command.account,
                                (), ("", "", ""), 0, ZERO, False)

    def _readback(self, command, tx_hash):
        ledger = self._ledger(command)
        key, v = command.doc_id, command.v
        doc, target = document_id(key), self.targets[command.action]
        try:
            r = ledger.client.lookup(command.operation_id, tx_hash, doc, v, target)
            if r is None:
                return None
            ledger.validate_receipt(r)
            if tx_hash and r.tx_hash != tx_hash:
                raise LedgerUnavailable("回读交易哈希不符")
            if (not isinstance(r.changes, tuple) or not r.changes
                    or any(not isinstance(e, Changed) or e.id != doc
                           or address(e.actor) != address(command.account) for e in r.changes)):
                raise LedgerUnavailable("回读文档或签名人不符")
            last = r.changes[-1]
            if (last.version, last.state) != (v, target):
                raise LedgerUnavailable("回读事件与操作不符")
            if len(r.changes) > 1:
                old = r.changes[0]
                if not (len(r.changes) == 2 and target == 2 and old.state == 4 and 0 < old.version < v
                        and ledger.read(key, old.version)["status"] == "expired"):
                    raise LedgerUnavailable("换版事件不匹配")
            record = ledger.read(key, v)
            owner = ledger.get_owner(key)
            actor = owner if target == 1 else record["reviewer"]
            # revoke 保留原审批人，废止操作者以签名事件为准。
            hashes = tuple(record[k] for k in ("file_hash", "merkle", "meta_hash"))
            if (hashes != command.hashes or record["status"] != STATES[target]
                    or (target != 5 and address(actor) != address(command.account))):
                raise LedgerUnavailable("回读摘要、角色或状态不匹配")
            events = tuple((key, e.version, STATES[e.state]) for e in r.changes)
            return Confirmation(r.tx_hash, r.block_number, self.contract_address, command.account,
                                events, hashes, ledger.get_active(key), owner, True, r)
        except OSError as exc:
            raise ConnectionError("读取回执失败") from exc
