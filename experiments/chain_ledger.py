"""C 组真实联盟链账本：链上隔离命名空间、真实回执与实验库投影。"""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
from time import sleep
import uuid

from backend.air import AirClient, Signer
from backend.chain_client import ChainError
from backend.fisco import FiscoLedger, STATES, address
from backend.ledger import LedgerUnavailable, MissingRecord, commitment


class ChainUnavailable(RuntimeError):
    """C 组真实联盟链不可用或回执不可信，禁止回退本地账本。"""


def _occurred_at(receipt) -> datetime:
    if not receipt.timestamp:
        raise ChainUnavailable("链上回执缺少确认区块时间")
    text = receipt.timestamp[:-1] + "+00:00" if receipt.timestamp.endswith("Z") else receipt.timestamp
    try:
        value = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ChainUnavailable("链上回执时间格式无效") from exc
    if value.utcoffset() is None:
        raise ChainUnavailable("链上回执时间缺少时区")
    return value


class MappedFiscoLedger:
    """把本地实验文档 ID 映射到本次批次的链上隔离 ID。"""

    kind = "fisco"
    mode = "FISCO BCOS 实验链"

    def __init__(self, session: "ChainExperimentLedger"):
        self.session = session

    def read(self, key: str, version: int) -> dict:
        record = self.session._read_record(self.session.chain_key(key), version, attempts=12)
        return {**record, "id": key}

    def identities(self, row: dict, record: dict) -> tuple[bool, bool]:
        chain_key = self.session.chain_key(row["id"])
        return self.session.reader.identities(
            {**row, "id": chain_key},
            {**record, "id": chain_key},
        )


class ChainExperimentLedger:
    """在独立实验合约上写入并投影真实回执；按场景与目标文档隔离链上 ID。"""

    kind = "fisco"
    mode = "FISCO BCOS 实验链"

    def __init__(self, *, reviewer_name: str = "实验复核"):
        if os.getenv("LEDGER_MODE", "local") != "fisco":
            raise ChainUnavailable(
                "C 组需要真实联盟链：请设置 LEDGER_MODE=fisco 与独立实验合约配置，"
                "不能用本地模拟账本冒充 chain。"
            )
        contract = os.getenv("EXPERIMENT_CONTRACT") or os.getenv("FISCO_CONTRACT")
        if contract == "unavailable":
            raise ChainUnavailable("实验链未就绪")
        cert_dir = os.getenv("FISCO_CERT_DIR")
        keys_dir = os.getenv("FISCO_KEYS")
        if not contract or not cert_dir or not keys_dir:
            raise ChainUnavailable("C 组真实联盟链缺少 FISCO_CONTRACT、FISCO_CERT_DIR 或 FISCO_KEYS")
        try:
            self.contract = address(contract)
            self.publisher_signer = Signer(Path(keys_dir) / "experiment-publisher.key")
            self.reviewer_signer = Signer(Path(keys_dir) / "experiment-reviewer.key")
        except (OSError, LedgerUnavailable, KeyError) as exc:
            raise ChainUnavailable(f"无法加载实验链签名账户: {exc}") from exc
        if self.publisher_signer.account == self.reviewer_signer.account:
            raise ChainUnavailable("实验链发布员与审核员必须是不同账户")
        try:
            self.publisher = FiscoLedger(AirClient(self.contract, self.publisher_signer, node=2))
            self.reviewer = FiscoLedger(AirClient(self.contract, self.reviewer_signer, node=0))
            self.reader = FiscoLedger(AirClient(self.contract, node=0))
            self.group = self.reader.client.group
            self.chain = self.reader.client.chain
            self.deployment_block = int(os.getenv("EXPERIMENT_BLOCK") or os.getenv("FISCO_REGISTRY_BLOCK", "1") or 1)
            height, _ = self.reader.client.reader.probe(self.reader.client.node)
            if self.deployment_block < 1 or height < self.deployment_block:
                raise ChainUnavailable("实验合约部署高度无效或节点未就绪")
            if (self.reader.client.call("publishers", self.publisher_signer.account) is not True
                    or self.reader.client.call("reviewers", self.reviewer_signer.account) is not True
                    or self.reader.client.call("reviewers", self.publisher_signer.account) is True
                    or self.reader.client.call("publishers", self.reviewer_signer.account) is True):
                raise ChainUnavailable("实验链角色授权或发布/审核隔离不符")
        except ChainUnavailable:
            raise
        except (LedgerUnavailable, ChainError, OSError, ValueError, TypeError, KeyError) as exc:
            raise ChainUnavailable(f"无法连接真实联盟链: {exc}") from exc

        self.publisher_account = self.publisher_signer.account
        self.reviewer_account = self.reviewer_signer.account
        self.reviewer_name = reviewer_name
        self.batch = "exp-" + uuid.uuid4().hex[:12]
        self.scene = ""
        self.target = ""
        self.db = None
        self.states: dict[str, dict[int, dict]] = {}
        self.mapped_ledger = MappedFiscoLedger(self)

    def info(self) -> dict:
        return {
            "mode": "fisco",
            "contract": self.contract,
            "group_id": self.group,
            "chain_id": self.chain,
            "deployment_block": self.deployment_block,
            "batch": self.batch,
            "publisher_account": self.publisher_account,
            "reviewer_account": self.reviewer_account,
        }

    def bind_identity(self, db) -> None:
        db.execute("UPDATE users SET account=%s WHERE id='experiment-publisher'",
                   (self.publisher_account,))
        db.execute("UPDATE users SET account=%s WHERE id='experiment-reviewer'",
                   (self.reviewer_account,))

    def begin(self, db, case: dict) -> None:
        self.db = db
        self.scene = case["scene"]
        self.target = case["doc_id"]

    def chain_key(self, doc_id: str) -> str:
        if doc_id == self.target and self.scene == "version":
            namespace = "version"
        elif doc_id == self.target and self.scene == "pending":
            namespace = "pending"
        else:
            namespace = "base"
        return f"{self.batch}:{namespace}:{doc_id}"

    def _versions(self, chain_key: str) -> dict[int, dict]:
        return self.states.setdefault(chain_key, {})

    def _read_record(self, chain_key: str, version: int, *, attempts: int = 20) -> dict:
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                return self.reader.read(chain_key, version)
            except (MissingRecord, LedgerUnavailable) as exc:
                last = exc
                if attempt + 1 < attempts:
                    sleep(0.25)
        if last is not None:
            raise last
        raise ChainUnavailable("无法回读链上记录")

    def _verify_record(self, row: dict, record: dict, expect_status: str | None) -> None:
        file_hash, merkle, meta_hash = commitment(row)
        if (record["file_hash"], record["merkle"], record["meta_hash"]) != (
            file_hash, merkle, meta_hash
        ):
            raise ChainUnavailable("链上登记摘要与实验文档不一致")
        if expect_status is not None and record["status"] != expect_status:
            raise ChainUnavailable(f"链上版本状态异常: {record['status']} != {expect_status}")

    def _project_register(self, local_id: str, version: int, row: dict, entry: dict) -> None:
        receipt = entry["register_receipt"]
        record = entry["register_record"]
        occurred_at = _occurred_at(receipt)
        self.db.execute(
            """INSERT INTO registry(id,v,file_hash,merkle,meta_hash,status,reviewer)
               VALUES(%s,%s,%s,%s,%s,'pending',NULL)""",
            (local_id, version, record["file_hash"], record["merkle"], record["meta_hash"]),
        )
        for event in receipt.changes:
            self.db.execute(
                """INSERT INTO version_events(id,v,state,actor,occurred_at,ledger,tx_hash,block_number,contract)
                   VALUES(%s,%s,%s,%s,%s,'fisco',%s,%s,%s)""",
                (local_id, event.version, STATES[event.state], event.actor, occurred_at,
                 receipt.tx_hash, receipt.block_number, receipt.contract),
            )
        self.db.execute(
            """INSERT INTO ledger_operations(id,doc_id,v,action,actor_id,account,comment,mode,sync,
                   attempted,tx_hash,block_number,contract_address,confirmed_at)
               VALUES(%s,%s,%s,'register','experiment-publisher',%s,'实验隔离登记','fisco','confirmed',
                   true,%s,%s,%s,%s)""",
            (f"{local_id}:{version}:register", local_id, version, self.publisher_account,
             receipt.tx_hash, receipt.block_number, receipt.contract, occurred_at),
        )
        self.db.execute("UPDATE docs SET sync='confirmed', tx_hash=%s WHERE id=%s AND v=%s",
                        (receipt.tx_hash, local_id, version))

    def register(self, row: dict) -> dict:
        if self.db is None:
            raise ChainUnavailable("C 组链账本尚未绑定实验数据库")
        local_id = row["id"]
        version = int(row["v"])
        chain_key = self.chain_key(local_id)
        versions = self._versions(chain_key)
        entry = versions.get(version)
        if entry is None:
            if version != len(versions) + 1:
                raise ChainUnavailable("链上版本登记顺序异常")
            try:
                receipt = self.publisher.register({**row, "id": chain_key})
                record = self._read_record(chain_key, version)
            except (LedgerUnavailable, MissingRecord, ChainError, OSError,
                    ValueError, TypeError, KeyError, TimeoutError) as exc:
                raise ChainUnavailable(f"C 组链上登记失败: {exc}") from exc
            self._verify_record(row, record, "pending")
            entry = {
                "register_receipt": receipt,
                "register_record": record,
                "review_receipt": None,
                "review_record": None,
            }
            versions[version] = entry
        else:
            self._verify_record(row, entry["register_record"], None)
        self._project_register(local_id, version, row, entry)
        return entry["register_receipt"]

    def _project_review(self, local_id: str, version: int, action: str, entry: dict) -> None:
        receipt = entry["review_receipt"]
        record = entry["review_record"]
        occurred_at = _occurred_at(receipt)
        if action == "active":
            self.db.execute(
                "UPDATE registry SET status='expired' WHERE id=%s AND status='active' AND v<>%s",
                (local_id, version),
            )
            self.db.execute(
                "UPDATE registry SET status='active', reviewer=%s WHERE id=%s AND v=%s",
                (self.reviewer_name, local_id, version),
            )
        else:
            self.db.execute(
                "UPDATE registry SET status='rejected', reviewer=%s WHERE id=%s AND v=%s",
                (self.reviewer_name, local_id, version),
            )
        for event in receipt.changes:
            self.db.execute(
                """INSERT INTO version_events(id,v,state,actor,occurred_at,ledger,tx_hash,block_number,contract)
                   VALUES(%s,%s,%s,%s,%s,'fisco',%s,%s,%s)""",
                (local_id, event.version, STATES[event.state], event.actor, occurred_at,
                 receipt.tx_hash, receipt.block_number, receipt.contract),
            )
        self.db.execute(
            """INSERT INTO ledger_operations(id,doc_id,v,action,actor_id,account,comment,mode,sync,
                   attempted,tx_hash,block_number,contract_address,confirmed_at)
               VALUES(%s,%s,%s,%s,'experiment-reviewer',%s,'实验隔离审核','fisco','confirmed',
                   true,%s,%s,%s,%s)""",
            (f"{local_id}:{version}:{action}", local_id, version,
             "approve" if action == "active" else "reject", self.reviewer_account,
             receipt.tx_hash, receipt.block_number, receipt.contract, occurred_at),
        )
        self.db.execute("UPDATE docs SET sync='confirmed', tx_hash=%s WHERE id=%s AND v=%s",
                        (receipt.tx_hash, local_id, version))

    def review(self, key: str, version: int, action: str, actor: str) -> dict:
        if self.db is None:
            raise ChainUnavailable("C 组链账本尚未绑定实验数据库")
        if action not in ("active", "rejected"):
            raise ValueError("不支持的审核动作")
        chain_key = self.chain_key(key)
        entry = self._versions(chain_key).get(int(version))
        if entry is None:
            raise ChainUnavailable("审核前未登记链上版本")
        if entry["review_receipt"] is None:
            try:
                receipt = self.reviewer.review(chain_key, int(version), action, actor)
                record = self._read_record(chain_key, int(version))
            except (LedgerUnavailable, MissingRecord, ChainError, OSError,
                    ValueError, TypeError, KeyError, TimeoutError) as exc:
                raise ChainUnavailable(f"C 组链上审核失败: {exc}") from exc
            expected = "active" if action == "active" else "rejected"
            if (record["status"] != expected
                    or record["reviewer"] is None
                    or address(record["reviewer"]) != address(self.reviewer_account)):
                raise ChainUnavailable("链上审核回读与预期不符")
            entry["review_receipt"] = receipt
            entry["review_record"] = record
        else:
            expected = "active" if action == "active" else "rejected"
            if entry["review_record"]["status"] != expected:
                raise ChainUnavailable("链上审核缓存状态异常")
        self._project_review(key, int(version), action, entry)
        return entry["review_receipt"]
