"""本地开发替身。生产适配器需按合约读写，禁止静默切回本地。"""
from .knowledge import digest, root
import json


def commitment(row):
    meta = [row[k] for k in ("title", "org", "author")]
    return (digest(row["raw"]), root(json.loads(row["chunks"])),
            digest(json.dumps(meta, ensure_ascii=False).encode()))


class LocalLedger:
    mode = "本地模拟账本"

    def __init__(self, db):
        self.db = db

    def register(self, row):
        self.db.execute("INSERT INTO registry VALUES(%s,%s,%s,%s,%s,'pending',NULL)",
                        (row["id"], row["v"], *commitment(row)))

    def read(self, key, v):
        return dict(self.db.execute("SELECT * FROM registry WHERE id=%s AND v=%s", (key,v)).fetchone())

    def review(self, key, v, action, actor):
        state = self.read(key, v)["status"]
        if state != ("active" if action == "revoked" else "pending"):
            raise ValueError("版本状态已变化")
        if action == "active":
            self.db.execute("UPDATE registry SET status='expired' WHERE id=%s AND status='active'", (key,))
        self.db.execute("UPDATE registry SET status=%s, reviewer=%s WHERE id=%s AND v=%s",
                        (action,actor,key,v))
