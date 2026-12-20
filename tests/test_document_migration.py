"""旧 SQLite 文档进入 PostgreSQL 后，历史状态和原始登记值必须保留。"""
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from backend import database
from backend.ledger import LocalLedger, commitment
from backend.rag import inspect
from tests.isolation import isolated


class DocumentMigration(unittest.TestCase):
    def test_cross_org_conflict_rolls_back(self):
        self.enterContext(isolated(with_samples=False))
        with database.connection() as db:
            db.execute("""INSERT INTO docs(id,v,title,org,author,raw,chunks)
                          VALUES('mixed',1,'A','学生处','a','x','[]'),
                                ('mixed',2,'A','教务处','b','y','[]')""")
        with self.assertRaisesRegex(RuntimeError, "mixed"):
            database.initialize()
        with database.connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM knowledge_bases").fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM docs WHERE org_id IS NOT NULL").fetchone())

    def test_versions_survive_reinitialization(self):
        self.enterContext(isolated(with_samples=False))
        path = Path(self.enterContext(TemporaryDirectory())) / "campus.db"
        expected = []
        with closing(sqlite3.connect(path)) as old:
            old.execute("CREATE TABLE docs(id,v,title,org,author,raw,chunks,created)")
            old.execute("CREATE TABLE registry(id,v,file_hash,merkle,meta_hash,status,reviewer)")
            for v, status, limit in [(1, "expired", 10), (2, "active", 8), (3, "pending", 6)]:
                text = f"成绩排名前 {limit}%。"
                row = dict(id="legacy-award", v=v, title="奖学金办法", org="旧学生处",
                           author="原发布员", raw=text.encode(), chunks=json.dumps([text]),
                           created=f"2025-01-0{v} 08:00:00")
                hashes = commitment(row)
                if v == 3:
                    # 模拟存量数据被改动。导入时重新签发摘要会掩盖异常。
                    row["raw"] = b"changed"
                reviewer = None if v == 3 else "原审核员"
                old.execute("INSERT INTO docs VALUES(:id,:v,:title,:org,:author,:raw,:chunks,:created)", row)
                old.execute("INSERT INTO registry VALUES(?,?,?,?,?,?,?)",
                            (row["id"], v, *hashes, status, reviewer))
                expected.append((row, hashes, status, reviewer))
            old.commit()

        with database.connection() as db:
            database.import_legacy(db, path)
        for _ in range(2):
            database.initialize()
            with database.connection() as db:
                self.assertEqual(db.execute("""SELECT count(*) AS n FROM documents m
                    JOIN knowledge_bases k ON k.id=m.kb_id WHERE k.legacy AND m.id='legacy-award'"""
                    ).fetchone()["n"], 1)
                rows = db.execute("""SELECT d.*, o.name AS org_name FROM docs d
                    JOIN orgs o ON o.id=d.org_id WHERE d.id='legacy-award' ORDER BY seq""").fetchall()
                self.assertEqual(len(rows), len(expected))
                for row, (original, hashes, status, reviewer) in zip(rows, expected):
                    self.assertEqual({k: row[k] for k in original}, original)
                    self.assertEqual(row["org_name"], original["org"])
                    info = inspect(row, LocalLedger(db))
                    self.assertEqual((info["file_hash"], info["merkle"], info["meta_hash"]), hashes)
                    self.assertEqual((info["status"], info["reviewer"]), (status, reviewer))
                    self.assertEqual(info["valid"], row["v"] != 3)
