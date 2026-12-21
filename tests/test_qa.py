"""Q01–06、检索与实验契约。默认只用临时 PostgreSQL，不请求外部服务。"""
import asyncio
import csv
import json
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi.testclient import TestClient

from backend import main, rag, chat
from backend.database import connection
from backend.embeddings import Encoder, EmbeddingUnavailable, sync_vectors
from backend.knowledge import parse_file, root
from backend.retrieval import select, versions, ranked, support, normalize
from experiments.member5 import run_trial
from experiments.member5_demo import demo
from tests.isolation import isolated, sign_in


class Rules(unittest.TestCase):
    def test_parser(self):
        raw = ("\ufeff\n  " + "甲"*401 + "\r\n\n  乙 ").encode()
        for suffix in (".TXT", ".md"):
            self.assertEqual(parse_file(raw, suffix), ["甲"*400, "甲", "乙"])
        for raw, suffix in [(b"", ".md"), (b"\x00", ".txt"), (b"x", ".exe")]:
            with self.assertRaises(ValueError):
                parse_file(raw, suffix)
        first = ["校级奖学金申请条件包括学年成绩排名位于专业前 10%，且本学年无纪律处分。",
                 "奖学金申请材料包括申请表和成绩单。", "申请材料交至学生处。"]
        self.assertEqual(root(first), "44c5b071a09719f5abd758f4a186fad2b2e95d46663b75df7449efc11c9d7c3a")
        first[0] = first[0].replace("10%", "8%")
        self.assertEqual(root(first), "dcc0db66dc05f1e9de3aba08853cb1a3049191c1285f5d558292e50d3388b667")

    def test_topics(self):
        with (main.BASE/"experiments/cases.csv").open(encoding="utf-8-sig") as file:
            cases = list(csv.DictReader(file))
        rows = [dict(id=r["doc_id"], v=1, title=r["title"], chunks=json.dumps([r["v1_text"]]))
                for r in cases[:6]]
        for r in cases[:6] + cases[-6:]:
            query = normalize(r["question"])
            hits = ranked(rows, query, {})
            valid = [hit["doc_id"] for hit in hits if not support(query,
                next(row["title"] for row in rows if row["id"] == hit["doc_id"]),
                hit["text"], hit["keyword"], 0)]
            self.assertEqual(valid, [r["doc_id"]] if r["scene"]=="normal" else [], r["case_id"])
        self.assertTrue(support("自习室开放时间", "实验室", "实验室开放时间为8:30", 0.8, 0.99))

    def test_citations(self):
        sources = [dict(text="成绩前10%"), dict(text="学分上限30分"), dict(text="申请材料交至学生处")]
        value = rag.grounded("申请材料交至学生处[3]。成绩前10%[1]。", sources)
        self.assertEqual(value["answer"], "申请材料交至学生处[1]。成绩前10%[2]。")
        self.assertEqual(value["sources"], [sources[2], sources[0]])
        for text in ("[1]", "成绩前90%[1]", "成绩前10%[2]", "成绩前10%[99]", "无引用",
                     "成绩前10%[0]", "成绩前10%[1]。另外免费", None):
            with self.assertRaises(rag.ModelFailure, msg=str(text)):
                rag.grounded(text, sources)
        self.assertEqual(rag.grounded("依据不足", sources)["mode"], "refused")

    def test_embedding_contract(self):
        enc = Encoder("http://test", "test", "1", 2)
        for vector in ([0], [0,0], [1,2,3], [1, "nan"]):
            with patch("backend.embeddings.httpx.post") as post:
                post.return_value.json.return_value = {"data":[dict(index=0, embedding=vector)]}
                with self.assertRaises(EmbeddingUnavailable):
                    enc.encode(["中文"])

    def test_routes(self):
        paths = main.app.openapi()["paths"]
        ops = [op["operationId"] for path in paths.values() for op in path.values()]
        for n in range(1,7):
            self.assertEqual(ops.count(f"Q0{n}"), 1)
        self.assertIn("text/event-stream", paths["/api/v1/ask/stream"]["post"]["responses"]["200"]["content"])

    def test_disconnect(self):
        async def disconnect():
            request = Mock()
            request.is_disconnected = AsyncMock(return_value=True)
            data = chat.Ask(question="奖学金条件", kb_ids=["k"], chat_id="own")
            cancelled = asyncio.Event()

            async def waiting(*args):
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled.set()

            with patch.object(chat, "prepare", return_value=("奖学金条件", [])), \
                    patch.object(chat, "finish", waiting), patch.object(chat, "save") as save:
                stream = await chat.stream(data, request, Mock())
                self.assertEqual([x async for x in stream.body_iterator], [])
                save.assert_not_called()
                self.assertTrue(cancelled.is_set())
        asyncio.run(disconnect())


class Integration(unittest.TestCase):
    def test_versions(self):
        with patch.dict(os.environ, LLM_API_KEY="", EMBEDDING_BASE_URL=""):
            result = demo()
        self.assertTrue(result["history_hidden"])


class QA(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, EMBEDDING_BASE_URL="", LLM_API_KEY=""))
        self.enterContext(isolated())
        self.c = self.enterContext(TestClient(main.app))
        self.user = sign_in(self.c, "student")
        with connection() as db:
            self.kbs = {r["org_id"]:r["id"] for r in db.execute("SELECT id,org_id FROM knowledge_bases")}
        self.kb = self.kbs["student-office"]
        self.q = "奖学金申请条件是什么？"

    def post(self, path="/ask", status=200, **changes):
        data = dict(question=self.q, kb_ids=[self.kb]) | changes
        result = self.c.post("/api/v1"+path, headers=self.user, json=data)
        self.assertEqual(result.status_code, status, result.text[:300])
        if status != 200:
            self.assertEqual(result.json()["request_id"], result.headers["x-request-id"])
        if status == 200 and path.endswith("stream"):
            return [(part.splitlines()[0][7:],json.loads(part.splitlines()[1][6:]))
                    for part in result.text.strip().split("\n\n")]
        return result.json()

    def create(self):
        response = self.c.post("/api/v1/chats", headers=self.user, json={"title":"奖学金","kb_ids":[self.kb]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def test_scope_and_validation(self):
        self.assertEqual(self.c.post("/api/v1/ask", json={"question":self.q,"kb_ids":[self.kb]}).status_code,401)
        for body in (dict(question="  好 "), dict(question="甲"*301), dict(kb_ids=[]),
                     dict(kb_ids=[self.kb]*2), dict(trusted=False), dict(group="plain"), dict(chat_id=None)):
            self.post(status=422, **body)
        self.post(question="奖学")
        self.post(question="甲"*300)
        self.post(kb_ids=[self.kb,"unknown"],status=404)
        self.assertFalse(self.post(kb_ids=[self.kbs["cs"]])["sources"])
        self.assertEqual(self.post(question="自习室开放时间",kb_ids=[self.kbs["cs"]])["mode"],"refused")
        self.assertIn("17:30", self.post(question="实验室的开放时间是什么？",kb_ids=[self.kbs["cs"]])["answer"])
        with connection() as db:
            db.execute("UPDATE knowledge_bases SET enabled=false WHERE id=%s", (self.kb,))
        self.post(status=404)

    def test_conversations(self):
        url = "/api/v1/chats"
        self.assertEqual(self.c.post(url,headers=self.user,json=dict(title="a",kb_ids=[])).status_code,422)
        chat_id = self.create()
        item = url + "/" + chat_id
        self.post(status=400,chat_id=chat_id,kb_ids=[self.kbs["cs"]])
        first = self.post(chat_id=chat_id)
        second = self.post(chat_id=chat_id,question="那现在呢？")
        self.assertIn("10%",second["answer"])
        self.assertEqual(self.post(chat_id=chat_id, question="明天的天气是什么？")["mode"],"refused")
        page = self.c.get(item+"/turns?size=1", headers=self.user).json()
        self.assertEqual(page["total"],3)
        self.assertEqual(page["items"][0]["result"],first)
        self.assertEqual(self.c.get(url+"?q=奖",headers=self.user).json()["items"][0]["id"],chat_id)
        self.assertEqual(self.c.get(url+"?size=101",headers=self.user).status_code,422)
        other = self.c.post("/api/v1/auth/register",json=dict(username="other",password="test-only")).json()
        auth = {"Authorization":"Bearer "+other["access_token"]}
        self.assertEqual(self.c.get(url,headers=auth).json()["total"],0)
        self.assertEqual(self.c.get(item+"/turns",headers=auth).status_code,404)
        self.assertEqual(self.c.delete(item,headers=auth).status_code,404)
        self.assertEqual(self.c.post("/api/v1/ask",headers=auth,json=dict(
            question=self.q,kb_ids=[self.kb],chat_id=chat_id)).status_code,404)
        self.assertEqual(self.c.delete(item,headers=self.user).json(),{"ok":True})
        self.post(status=404,chat_id=chat_id)
        self.assertEqual(self.c.get(item+"/turns",headers=self.user).status_code,404)

    def test_failures_and_stream(self):
        key = self.create()
        events = self.post("/ask/stream", chat_id=key)
        self.assertEqual([kind for kind,_ in events].count("done"),1)
        self.assertEqual("".join(v["text"] for kind,v in events if kind=="delta"),events[-1][1]["answer"])
        with patch.dict(os.environ, LLM_API_KEY="test",LLM_BASE_URL="http://test",LLM_MODEL="stub"):
            with patch("httpx.AsyncClient.post", side_effect=httpx.ReadTimeout("timeout")):
                self.post(status=502)
                failure = self.post("/ask/stream", chat_id=key)
                self.assertEqual([k for k,_ in failure],["error"])
                self.assertEqual(set(failure[0][1]),{"code","message","request_id"})
            with patch("httpx.AsyncClient.post") as post:
                post.return_value = httpx.Response(200,request=httpx.Request("POST","http://test"),
                    json={"choices":[{"message":{"content":"学年成绩排名位于专业前10%[1]。"}}]})
                value = self.post()
                self.assertEqual(value["mode"],"generated")
                self.assertEqual(len(value["sources"]),1)
                self.assertNotIn("实验室",str(post.call_args.kwargs["json"]))
        with patch.dict(os.environ, LEDGER_MODE="fisco"):
            self.post(status=503)
        self.post("/ask/stream",status=422,trusted=False)
        with connection() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM chat_turns").fetchone()["n"],1)
            self.assertEqual(db.execute("SELECT count(*) AS n FROM question_metrics").fetchone()["n"],4)

    def test_tampering(self):
        self.assertIn("10%", self.post()["answer"])
        for field in ("raw","chunks","author","sync","author_id"):
            with self.subTest(field=field):
                with connection() as db:
                    row = db.execute("SELECT * FROM docs WHERE org_id='student-office'").fetchone()
                    value = dict(raw=b"bad", chunks='["奖学金申请条件为前90%。"]', author="其他",
                                 sync="processing", author_id="student")[field]
                    db.execute(f"UPDATE docs SET {field}=%s WHERE id=%s",(value,row["id"]))
                with patch("backend.rag.httpx.AsyncClient.post") as post, patch.dict(os.environ,LLM_API_KEY="test"):
                    self.assertEqual(self.post()["mode"],"refused")
                    post.assert_not_called()
                with connection() as db:
                    db.execute(f"UPDATE docs SET {field}=%s WHERE id=%s",(row[field],row["id"]))

    def test_vectors_and_trials(self):
        with connection() as db:
            if not db.execute("SELECT to_regclass('chunk_vectors') AS t").fetchone()["t"]:
                self.skipTest("该数据库无 pgvector")
            encoder = Encoder("http://test","test","1",2)
            rows = versions(db,[self.kb])
            with patch.object(Encoder,"encode",side_effect=lambda xs:["[1,0]"]*len(xs)), \
                    patch.object(Encoder,"configured",return_value=encoder):
                self.assertEqual(sync_vectors(db,rows,encoder),2)
                self.assertEqual(sync_vectors(db,rows,encoder),0)
                _, sources, _, trace = select(db,rows,self.q)
                self.assertEqual(len(sources),1)
                self.assertEqual(trace["retrieved"][0]["semantic"],1)
                self.assertIn("keyword_rank",trace["retrieved"][0])
            with patch("backend.retrieval.local_check",side_effect=AssertionError):
                trial = run_trial(db,[self.kb],self.q,group="plain")
                self.assertFalse(trial["citations"][0]["verified"])
            self.assertEqual(run_trial(db,[self.kb],self.q,group="chain")["error"],"VerificationUnavailable")
            with patch.dict(os.environ,CAMPUS_TEST_SCHEMA=""):
                with self.assertRaises(ValueError):
                    run_trial(db,[self.kb],self.q,group="plain")

    def test_verifier_boundary(self):
        with patch.dict(os.environ, LEDGER_MODE="fisco"), \
                patch.object(main.app.state, "verifier", create=True) as adapter:
            adapter.side_effect = httpx.ConnectError("unavailable")
            self.post(status=503)
            adapter.side_effect = lambda db, r: dict(doc_id=r["id"], v=r["v"], ledger="fisco",
                status="active", eligible=False, reasons=["issuer_mismatch"])
            self.assertEqual(self.post()["mode"], "refused")
        with connection() as db:
            db.execute("UPDATE docs SET raw='broken' WHERE org_id='student-office'")
        with patch.dict(os.environ, EMBEDDING_BASE_URL="http://test"), \
                patch.object(Encoder, "encode") as encode:
            self.assertEqual(self.post()["mode"], "refused")
            encode.assert_not_called()
