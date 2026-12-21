"""v1 交易日志。网络调用必须在数据库事务外执行，超时后只回读。"""
from dataclasses import dataclass
from datetime import datetime
import os
from typing import Protocol
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .database import connection
from .ledger import LocalLedger, commitment
from .fisco import save_events

STATES = {"register":"pending", "approve":"active", "reject":"rejected", "revoke":"revoked"}


@dataclass(frozen=True)
class Command:
    operation_id: str
    doc_id: str
    v: int
    action: str
    account: str
    hashes: tuple[str, str, str]


@dataclass(frozen=True)
class Receipt:
    tx_hash: str
    block_number: int
    contract_address: str
    account: str
    # 适配器将 Changed 事件解码为 (doc_id, v, state)。
    events: tuple[tuple[str, int, str], ...]
    hashes: tuple[str, str, str]
    active_v: int
    owner: str
    success: bool


class Gateway(Protocol):
    contract_address: str

    def submit(self, command: Command) -> str: ...
    def readback(self, command: Command, tx_hash: str | None) -> Receipt | None: ...


def apply_decision(db, op):
    if op["action"] == "register":
        return
    LocalLedger(db).review(op["doc_id"], op["v"], STATES[op["action"]], op["username"])
    db.execute("""INSERT INTO reviews(doc_id,v,reviewer_id,action,comment)
                  VALUES(%s,%s,%s,%s,%s)""",
               (op["doc_id"],op["v"],op["actor_id"],op["action"],op["comment"]))


def record_operation(db, row, user, action, comment=""):
    mode = os.getenv("LEDGER_MODE", "local")
    if mode not in ("local", "fisco") or (mode == "fisco" and not user.account):
        raise HTTPException(503, "链模式或签名账户未配置")
    if mode == "fisco" and (row["v"] != 1 or action != "register"):
        owner = db.execute("""SELECT account FROM ledger_operations
            WHERE mode='fisco' AND action='register' AND doc_id=%s AND v=1 AND sync='confirmed'""",
            (row["id"],)).fetchone()
        if not owner:
            raise HTTPException(409, "未找到首版链上登记")
        if (owner["account"] == user.account) != (action == "register"):
            raise HTTPException(403, "换版须使用原发布账户，审核须使用独立账户")
    key = uuid4().hex
    op = db.execute("""INSERT INTO ledger_operations
        (id,doc_id,v,action,actor_id,account,comment,mode,sync)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,'processing') RETURNING *""",
        (key,row["id"],row["v"],action,user.id,user.account,comment,mode)).fetchone()
    if mode == "local":
        apply_decision(db, dict(op,username=user.username))
        db.execute("""UPDATE ledger_operations SET sync='confirmed',confirmed_at=now()
                      WHERE id=%s""", (key,))
        return "confirmed"
    db.execute("UPDATE docs SET sync='processing',tx_hash=NULL WHERE id=%s AND v=%s",
               (row["id"],row["v"]))
    return "processing"


def matches(db, op, receipt, contract):
    key, v, action = op["doc_id"], op["v"], op["action"]
    prev = db.execute("SELECT v FROM registry WHERE id=%s AND status='active'", (key,)).fetchone()
    active = prev["v"] if prev else 0
    expected = [(key, v, STATES[action])]
    if action == "approve":
        if active:
            expected.insert(0, (key, active, "expired"))
        active = v
    elif action == "revoke":
        active = 0
    registration = db.execute("""SELECT account FROM ledger_operations
        WHERE doc_id=%s AND action='register' AND mode='fisco' ORDER BY v LIMIT 1""", (key,)).fetchone()
    return (receipt.success and bool(receipt.tx_hash) and receipt.block_number >= 0
            and (not op["tx_hash"] or receipt.tx_hash == op["tx_hash"])
            and bool(contract) and receipt.contract_address == contract
            and receipt.account == op["account"] and registration is not None
            and receipt.owner == registration["account"]
            and (receipt.account == receipt.owner) == (action == "register")
            and receipt.active_v == active and list(receipt.events) == expected)


def reconcile(operation_id: str, gateway: Gateway):
    """处理已提交到数据库的操作。调用方由链团队接入；重复调用不重发交易。"""
    with connection() as db:
        op = db.execute("""SELECT l.*,u.username,r.file_hash,r.merkle,r.meta_hash
            FROM ledger_operations l JOIN users u ON u.id=l.actor_id
            JOIN registry r ON (r.id,r.v)=(l.doc_id,l.v)
            WHERE l.id=%s AND l.mode='fisco' FOR UPDATE OF l""", (operation_id,)).fetchone()
        if not op:
            raise ValueError("未找到真实链操作")
        if op["sync"] == "confirmed":
            return "confirmed"
        if not op["attempted"]:
            db.execute("UPDATE ledger_operations SET attempted=true WHERE id=%s", (operation_id,))
    key, v = op["doc_id"], op["v"]
    cmd = Command(operation_id,key,v,op["action"],op["account"],
                  (op["file_hash"],op["merkle"],op["meta_hash"]))
    tx = op["tx_hash"]
    try:
        if not op["attempted"]:
            tx = gateway.submit(cmd)
            if tx:
                with connection() as db:
                    db.execute("""UPDATE ledger_operations SET tx_hash=%s WHERE id=%s
                                  AND sync<>'confirmed' AND tx_hash IS NULL""", (tx,operation_id))
        receipt = gateway.readback(cmd, tx)
    except (TimeoutError, ConnectionError):
        return op["sync"]
    if receipt is None:
        return op["sync"]
    with connection() as db:
        db.execute("SELECT id FROM documents WHERE id=%s FOR UPDATE", (key,))
        current = db.execute("SELECT * FROM ledger_operations WHERE id=%s FOR UPDATE",
                             (operation_id,)).fetchone()
        if current["sync"] == "confirmed":
            return "confirmed"
        row = db.execute("SELECT * FROM docs WHERE id=%s AND v=%s FOR UPDATE", (key,v)).fetchone()
        if (not matches(db, current, receipt, gateway.contract_address)
                or receipt.hashes != cmd.hashes or commitment(row) != cmd.hashes):
            db.execute("""UPDATE ledger_operations SET sync='failed',reason='receipt_mismatch'
                          WHERE id=%s""", (operation_id,))
            db.execute("UPDATE docs SET sync='failed' WHERE id=%s AND v=%s", (key,v))
            return "failed"
        apply_decision(db,op)
        raw = getattr(receipt, "verified_receipt", None)
        if raw is not None:
            save_events(db, key, raw, datetime.fromisoformat(raw.timestamp))
        db.execute("""UPDATE ledger_operations SET sync='confirmed',reason=NULL,tx_hash=%s,
            block_number=%s,contract_address=%s,events=%s,confirmed_at=now() WHERE id=%s""",
            (receipt.tx_hash,receipt.block_number,receipt.contract_address,Jsonb(receipt.events),operation_id))
        db.execute("UPDATE docs SET sync='confirmed',tx_hash=%s WHERE id=%s AND v=%s",
                   (receipt.tx_hash,key,v))
        return "confirmed"
