"""只模拟本机进程和 RPC，不会启停真实节点或连接数据库。"""
from contextlib import nullcontext, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from chain.network import fault_drill as drill
from tests import test_chain_api as api


class FaultDrill(unittest.TestCase):
    def setUp(self):
        self.app = api.ChainApi()
        self.addCleanup(self.app.doCleanups)
        self.app.setUp()
        self.rows = []
        self.commands = []
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(drill, "running", side_effect=self.running))
        self.enterContext(patch.object(drill, "control", side_effect=self.control))
        self.enterContext(patch.object(drill.time, "sleep", side_effect=AssertionError("unexpected retry")))

    def running(self):
        return drill.IDS - {f"node{i}" for i in self.app.offline}

    def control(self, name, action):
        self.commands.append((name, action))
        index = int(name[-1])
        if action == "stop":
            self.app.offline.add(index)
        else:
            self.app.offline.discard(index)

    def fetch(self, number):
        # 使用与真实容器相同的请求代码和 FastAPI 路由。
        stream = io.StringIO(json.dumps(dict(action="query", tx=api.TX, block=number, token="secret")))
        output = io.StringIO()
        self.app.http.base_url = "http://testserver/api/v1/"
        with patch.object(sys, "stdin", stream), redirect_stdout(output), \
                patch("httpx.Client", return_value=nullcontext(self.app.http)):
            exec(drill.WORKER, {})
        return json.loads(output.getvalue())

    def test_full_drill(self):
        drill.drill(self.rows, self.fetch, api.TX, True)
        self.assertEqual([len(row["processes"]) for row in self.rows], [4, 3, 0, 4])
        self.assertEqual(self.rows[1]["nodes"]["node3"]["height"], -1)
        self.assertEqual([v["status"] for v in self.rows[2]["http"].values()], [503] * 4)
        self.assertEqual(self.rows[-1]["block_hash"], self.rows[0]["block_hash"])
        with tempfile.TemporaryDirectory() as path:
            drill.report(Path(path), self.rows, api.TX, True, True)
            for f in ("result.json", "result.md"):
                text = (Path(path) / f).read_text(encoding="utf8")
                self.assertIn("CHAIN_UNAVAILABLE", text)
                self.assertNotIn("secret", text)
                self.assertNotIn("sensitive", text)

    def test_read_only(self):
        drill.drill(self.rows, self.fetch, api.TX, False)
        self.assertEqual(self.commands, [])

    def test_initial_mismatch_never_stops(self):
        with self.assertRaises(drill.ChainError):
            drill.drill(self.rows, self.fetch, "0x" + "77" * 32, True)
        self.assertEqual(self.commands, [])

    def test_interrupt_restores_only_node3(self):
        def interrupted(number):
            if self.app.offline:
                raise KeyboardInterrupt
            return self.fetch(number)
        with self.assertRaises(KeyboardInterrupt):
            drill.drill(self.rows, interrupted, api.TX, True)
        self.assertEqual(self.commands, [("node3", "stop"), ("node3", "start")])
        self.assertTrue(self.rows[-1]["passed"])

    def test_false_success_restores_all(self):
        def wrong(number):
            result = self.fetch(number)
            if not self.running():
                result["B04"][0] = 200
            return result
        with self.assertRaisesRegex(drill.ChainError, "B04"):
            drill.drill(self.rows, wrong, api.TX, True)
        self.assertEqual(self.running(), drill.IDS)
        self.assertFalse(self.rows[2]["passed"])
        self.assertTrue(self.rows[3]["passed"])

    def test_changed_hash_rejected(self):
        drill.drill(self.rows, self.fetch, api.TX, False)
        reply = self.fetch(1)
        reply["B03"][2]["items"][0]["hash"] = "0x" + "ef" * 32
        with self.assertRaises(drill.ChainError):
            drill.check({}, reply, drill.IDS, api.TX, self.rows[0])
