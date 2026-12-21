"""本地开发替身。生产适配器需按合约读写，禁止静默切回本地。"""
from .knowledge import digest, root
import json
import os
from contextlib import contextmanager


def chain_ledger():
    if not os.getenv("FISCO_CERT_DIR") or not os.getenv("FISCO_CONTRACT"):
        raise LedgerUnavailable("缺少链证书路径或合约地址")
    from .air import AirClient, functions
    from .chain_client import ChainClient, ChainError
    from .fisco import FiscoLedger
    try:
        config = ChainClient.configured()
        functions()
        return FiscoLedger(AirClient(config.contract))
    except (ChainError, OSError, ValueError) as exc:
        raise LedgerUnavailable("无效的链配置或 ABI") from exc


@contextmanager
def session(write=False):
    from .database import connection
    mode = os.getenv("LEDGER_MODE", "local")
    if mode == "fisco" and not write:
        ledger = chain_ledger()
        with connection(snapshot=True) as db:
            yield db, ledger
        return
    if mode != "local":
        raise LedgerUnavailable("真实链请使用 v1 文档写入与对账")
    with connection(snapshot=not write) as db:
        if write:
            db.execute("LOCK TABLE docs IN SHARE ROW EXCLUSIVE MODE")
        yield db, LocalLedger(db)


def read_chunks(row):
    try:
        texts = json.loads(row["chunks"])
    except (ValueError, TypeError):
        return []
    if not isinstance(texts, list) or not all(isinstance(t, str) and t for t in texts):
        return []
    return texts


def commitment(row, *, checking=False):
    chunks = read_chunks(row)
    if not chunks and not checking:
        raise ValueError("不能登记缺失或损坏的片段")
    meta = [row[k] for k in ("title", "org", "author")]
    return (digest(row["raw"]), root(chunks) if chunks else "",
            digest(json.dumps(meta, ensure_ascii=False).encode()))


class LocalLedger:
    mode = "本地模拟账本"
    kind = "local"

    def __init__(self, db):
        self.db = db

    def register(self, row):
        self.db.execute("INSERT INTO registry VALUES(%s,%s,%s,%s,%s,'pending',NULL)",
                        (row["id"], row["v"], *commitment(row)))
        self._event(row["id"], row["v"], "pending", row["author"])

    def _event(self, key, v, state, actor):
        if os.getenv("LEDGER_MODE", "local") == "fisco":
            # registry 是待同步的镜像，真实事件仅从独立回读的回执入库。
            return
        self.db.execute("INSERT INTO version_events(id,v,state,actor) VALUES(%s,%s,%s,%s)",
                        (key, v, state, actor))

    def read(self, key, v):
        row = self.db.execute("SELECT * FROM registry WHERE id=%s AND v=%s", (key,v)).fetchone()
        if not row:
            raise MissingRecord("没有登记记录")
        return row

    def identities(self, row, record):
        # 正式上传按稳定账号及机构核验。隔离样例走内部发布流程，只有登记署名。
        result = self.db.execute("""
            SELECT CASE WHEN d.author_id IS NULL THEN %s AND p.actor=d.author AND d.author=d.org||'发布员'
                        ELSE u.username=d.author AND u.enabled AND u.org_id=d.org_id
                             AND u.role='publisher' END AS issuer,
                   CASE WHEN d.author_id IS NULL THEN a.actor=r.reviewer AND a.actor<>d.author
                        ELSE reviewer.id<>d.author_id AND reviewer.org_id=d.org_id
                             AND reviewer.role='reviewer' AND reviewer.enabled
                             AND (a.actor IS NULL OR a.actor=reviewer.username) END AS approved
            FROM docs d JOIN registry r USING(id,v)
            LEFT JOIN users u ON u.id=d.author_id
            LEFT JOIN users reviewer ON reviewer.username=r.reviewer
            LEFT JOIN version_events p ON p.id=d.id AND p.v=d.v AND p.state='pending' AND p.ledger='local'
            LEFT JOIN version_events a ON a.id=d.id AND a.v=d.v AND a.state='active' AND a.ledger='local'
            WHERE d.id=%s AND d.v=%s""",
            (bool(os.getenv("CAMPUS_TEST_SCHEMA")), row["id"], row["v"])).fetchone()
        return bool(result["issuer"]), bool(result["approved"])

    def review(self, key, v, action, actor):
        state = self.read(key, v)["status"]
        if state != ("active" if action == "revoked" else "pending"):
            raise ValueError("版本状态已变化")
        if action == "active":
            old = self.db.execute("""UPDATE registry SET status='expired'
                WHERE id=%s AND status='active' RETURNING v""", (key,)).fetchone()
            if old:
                self._event(key, old["v"], "expired", actor)
        # 与合约一致，废止不覆盖原审批人。操作人另记在废止事件中。
        if action == "revoked":
            self.db.execute("UPDATE registry SET status='revoked' WHERE id=%s AND v=%s", (key,v))
        else:
            self.db.execute("UPDATE registry SET status=%s, reviewer=%s WHERE id=%s AND v=%s",
                            (action,actor,key,v))
        self._event(key, v, action, actor)


class MissingRecord(LookupError):
    """没有可供核对的登记记录。"""


class LedgerUnavailable(RuntimeError):
    """账本不可用或回执不可信，调用方不得改用本地结果。"""
