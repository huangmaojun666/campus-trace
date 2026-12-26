"""Q01–06、检索与实验契约。默认只用临时 PostgreSQL，不请求外部服务。"""
import asyncio
import csv
import json
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch
from tests.environment import environment

from fastapi.testclient import TestClient

from backend import chat, main, rag
from backend.offline_extract import evidence_for
from backend.database import connection
from backend.embeddings import Encoder, EmbeddingUnavailable
from backend.knowledge import parse_file, root
from backend.retrieval import select, versions, ranked, support, normalize
from experiments.member5 import run_trial
from experiments.member5_demo import demo
from tests.isolation import isolated, sign_in


class Rules(unittest.TestCase):
    def test_bm25_general_corpus(self):
        from backend.bm25 import search
        rows = [dict(id="d", title="观测手册", v=1, chunks=json.dumps([
            "滤光片存放在防潮箱中。", "光谱仪要在使用前通电预热20分钟。", "校准时使用氩灯。"]))]
        hits = search(rows, "光谱仪要预热多久？")
        self.assertEqual(hits[0]["chunk"], 2)
        self.assertGreater(hits[0]["score"], 0)
        self.assertFalse(search(rows, "ZZZYX"))
        self.assertEqual(search(rows, "那呢", ["滤光片存放"])[0]["chunk"], 1)

    def test_bm25_eligible_only(self):
        rows = [dict(id="d", v=v, title="观测手册", sync="confirmed", org="实验室",
                     chunks=json.dumps([f"光谱仪预热{v}分钟。"])) for v in (1, 2)]
        def verifier(db, row):
            return dict(ledger="fisco", eligible=row["v"] == 1, doc_id="d", v=row["v"],
                        status="active" if row["v"] == 1 else "pending", tx_hash="tx",
                        issuer_ok=True, approved=True, file_ok=True, root_ok=True, metadata_ok=True,
                        reasons=[] if row["v"] == 1 else ["pending"])
        with environment(LLM_API_KEY="local"), patch("backend.retrieval.normalize", side_effect=AssertionError):
            q, sources, metrics, trace = select(None, rows, "光谱仪预热多久？", group="chain", verifier=verifier)
        self.assertEqual(q, "光谱仪预热多久？")
        self.assertEqual([hit["v"] for hit in trace["retrieved"]], [1])
        self.assertEqual(metrics["blocked"], 1)
        self.assertEqual(sources[0]["tx_hash"], "tx")

    def test_generation(self):
        parts = [dict(verified=True, text=text) for text in
                 ("仪器通电预热20分钟。", "校准时使用氩灯。")]
        with environment(QA_ADAPTIVE="1", LLM_API_KEY="local", LLM_BASE_URL="http://test/v1",
                         LLM_MODEL="chat"), patch.object(rag.httpx.AsyncClient, "post",
                                                        new_callable=AsyncMock) as post:
            post.return_value = Mock()
            for content, mode in [("需要预热20分钟[1]，使用氩灯校准[2]。", "generated"),
                                  ("依据不足", "refused"), ("预热30分钟[1]", "refused"),
                                  ("预热20分钟[3]", "refused"), ("预热20分钟", "refused")]:
                post.return_value.json.return_value = {"choices": [{"message": {"content": content}}]}
                result = asyncio.run(rag.respond("预热多久，用什么校准？", parts))
                self.assertEqual(result["mode"], mode)
                self.assertEqual(result["sources"], parts if mode == "generated" else [])
            self.assertEqual(post.await_count, 5)
            self.assertEqual(post.call_args.args[0], "http://test/v1/chat/completions")
            self.assertEqual(asyncio.run(rag.respond("预热", [dict(parts[0], verified=False)])), rag.refusal())
            self.assertEqual(post.await_count, 5)
            post.side_effect = rag.httpx.ReadTimeout("timeout")
            self.assertEqual(asyncio.run(rag.respond("预热", parts)), rag.failed_answer("timeout"))
            with environment(LLM_API_KEY=""):
                self.assertEqual(asyncio.run(rag.respond("预热", parts)), rag.failed_answer("configuration"))

    def test_offline_materials(self):
        source = dict(doc_id="doc", title="奖学金评审办法", verified=True, text="奖学金申请材料包括申请表和成绩单。")
        delivery = dict(source, text="申请材料交至学生处。")
        with environment(QA_ADAPTIVE="0", LLM_API_KEY=""):
            for question, expected in [("奖学金申请需要哪些材料？", source), ("申请材料交到哪里？", delivery)]:
                answer = asyncio.run(rag.respond(question, [source, delivery]))
                self.assertEqual(answer["sources"], [expected])
                self.assertIn(expected["text"], answer["answer"])

    def test_payout_time(self):
        unrelated = [dict(doc_id="doc", verified=True, text=t) for t in (
            "奖学金申请材料包括申请表和成绩单。", "奖学金申请条件为排名前10%。",
            "奖学金申请截至10月1日，发放时间另行通知。")]
        payout = dict(unrelated[0], text="奖学金于每年12月发放。")
        with environment(QA_ADAPTIVE="0", LLM_API_KEY=""):
            for q in ("奖学金什么时候发？", "奖学金几月到账", "奖学金发放时间"):
                for source in unrelated:
                    self.assertFalse(evidence_for(q, [source]))
                answer = asyncio.run(rag.respond(q, unrelated))
                self.assertEqual(answer["mode"], "refused")
                self.assertEqual(answer["sources"], [])
                self.assertIn("未找到能明确回答", answer["answer"])
                positive = dict(payout, text="奖学金每年12月到账。") if "到账" in q else payout
                self.assertEqual(asyncio.run(rag.respond(q, unrelated + [positive]))["sources"], [positive])

    def test_evidence_required_across_topics(self):
        examples = [
            ("宿舍维修多少钱？", "宿舍维修需在线登记。", "宿舍维修收费为50元。"),
            ("图书馆借阅上限是多少册？", "图书馆借阅上限另行通知。", "图书馆借阅上限为10册。"),
            ("实验室开放时间是什么？", "实验室开放时间待定，培训时间为8:30。", "实验室开放时间为8:30。"),
            ("申请材料交到哪里？", "申请材料包括申请表和成绩单。", "申请材料交至教务处。"),
            ("社团报名联系人是谁？", "社团报名需填写表格。", "社团报名联系人是张老师。"),
            ("失物招领电话是多少？", "失物招领电话未公布。", "失物招领电话为12345678。"),
            ("请假超过几天需要审批？", "请假需要审批。", "学生请假超过3天，须经所在学院审批。"),
        ]
        with environment(QA_ADAPTIVE="0", LLM_API_KEY=""):
            for q, wrong, right in examples:
                with self.subTest(q=q):
                    source = dict(doc_id="d", verified=True, text=wrong)
                    self.assertEqual(asyncio.run(rag.respond(q, [source])), rag.refusal())
                    source["text"] += right
                    answer = asyncio.run(rag.respond(q, [source]))
                    self.assertIn(right, answer["answer"])
                    self.assertNotIn(wrong, answer["answer"])

    def test_partial_evidence_is_not_an_answer(self):
        for q, text in [
            ("奖学金申请材料和截止时间是什么？", "奖学金申请材料包括申请表。"),
            ("宿舍维修什么时候完成？", "宿舍维修完成后登记，门禁时间为22:00。"),
            ("实验室周末开放时间？", "实验室工作日开放时间为8:30。"),
            ("申请材料需要几份？", "申请材料包括申请表和成绩单。"),
            ("申请条件是什么？", "申请条件详见附件。"),
        ]:
            self.assertFalse(evidence_for(q, [dict(text=text)]), q)

    def test_history_hides_unrelated_fallback(self):
        parts = ["奖学金申请材料包括申请表和成绩单。", "校级奖学金申请条件包括专业前10%。"]
        sources = [dict(doc_id="doc", v=1, chunk=i, text=t) for i, t in enumerate(parts, 1)]
        result = dict(mode="extract", answer=" ".join(parts), sources=sources, fallback="citation")
        page = dict(items=[dict(question="奖学金什么时候发？", result=result)])
        with (patch.object(chat, "connection"), patch.object(chat, "owned"),
              patch.object(chat, "visible"), patch.object(chat, "paginate", return_value=page),
              patch.object(chat, "current_sources", return_value={("doc", 1): parts})):
            shown = chat.turns("chat", Mock())["items"][0]["result"]
        self.assertEqual(shown["mode"], "refused")
        self.assertIn("未找到能明确回答", shown["answer"])
        self.assertEqual(shown["sources"], [])
        self.assertNotIn("fallback", shown)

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
            if r["scene"] == "normal":
                self.assertTrue(evidence_for(query, [dict(text=r["v1_text"])]), query)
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

    def test_embedding_configuration(self):
        with environment(EMBEDDING_BASE_URL="http://127.0.0.1", EMBEDDING_DIM="0"):
            with self.assertRaises(EmbeddingUnavailable):
                Encoder.configured()

    def test_routes(self):
        paths = main.app.openapi()["paths"]
        ops = [op["operationId"] for path in paths.values() for op in path.values()]
        for n in range(1,7):
            self.assertEqual(ops.count(f"Q0{n}"), 1)
        self.assertIn("text/event-stream", paths["/api/v1/ask/stream"]["post"]["responses"]["200"]["content"])


class Integration(unittest.TestCase):
    def test_versions(self):
        with environment(LLM_API_KEY="", EMBEDDING_BASE_URL=""):
            result = demo()
        self.assertTrue(result["history_hidden"])


class QA(unittest.TestCase):
    def setUp(self):
        self.enterContext(environment(EMBEDDING_BASE_URL="", LLM_API_KEY=""))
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

    def test_admin_model_shared_with_students(self):
        admin = sign_in(self.c, "admin")
        url = "/api/v1/model-settings"
        settings = dict(base_url="https://api.example.org/v1/chat/completions", model="demo", api_key="secret-test")
        self.assertEqual(self.c.get(url).status_code, 401)
        for address in ("http://localhost:11434/v1", "https://127.0.0.1:1234", "http://192.168.1.100:8080/v1"):
            result = self.c.put(url, headers=admin, json=dict(settings, base_url=address, api_key=""))
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["base_url"], address)
        for address in ("file:///tmp", "https://example.org?token=key"):
            result = self.c.put(url, headers=admin, json=dict(settings, base_url=address))
            self.assertEqual(result.status_code, 422)
            self.assertNotIn("secret-test", result.text)
        for headers in (self.user, sign_in(self.c, "publisher"), sign_in(self.c, "reviewer")):
            for method, path in (("GET", url), ("PUT", url), ("DELETE", url), ("POST", url+"/test")):
                result = self.c.request(method, path, headers=headers, json=settings)
                self.assertEqual(result.status_code, 403)
        with patch.object(rag.httpx.AsyncClient, "post", new_callable=AsyncMock) as post:
            post.return_value = Mock(status_code=200)
            post.return_value.json.return_value = {"choices": [{"message": {"content": "成绩排名专业前10%[1]。"}}]}
            saved = self.c.put(url, headers=admin, json=settings)
            self.assertEqual(saved.json(), dict(model="demo", base_url="https://api.example.org/v1"))
            self.assertEqual(self.c.get(url, headers=admin).json(), saved.json())
            self.assertEqual(self.c.post(url+"/test", headers=admin).status_code, 200)
            self.c.post("/api/v1/auth/logout", headers=admin).raise_for_status()
            runtime = self.c.get("/api/v1/runtime", headers=self.user)
            self.assertEqual(runtime.json()["model"], "demo")
            self.assertNotIn("secret-test", runtime.text)
            self.assertNotIn("api.example.org", runtime.text)
            self.assertEqual(self.post()["mode"], "generated")
            self.assertEqual(self.post("/ask/stream")[-1][1]["mode"], "generated")
            self.assertEqual(post.await_count, 3)
            self.assertEqual(str(post.call_args.args[0]), "https://api.example.org/v1/chat/completions")
            self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer secret-test")
            self.assertEqual(post.call_args.kwargs["json"]["model"], "demo")
            admin = sign_in(self.c, "admin")
            self.assertEqual(self.c.delete(url, headers=admin).status_code, 200)
            self.assertIsNone(self.c.get(url, headers=admin).json())

            self.assertEqual(self.c.get("/api/v1/runtime", headers=self.user).json()["generation"], "extract")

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

    def test_atomic_first_turn_and_progress(self):
        with environment(LLM_API_KEY="configured", LLM_BASE_URL="", QA_ADAPTIVE="0"):
            self.post(status=502, start_chat=True)
        with connection() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM chats").fetchone()["n"], 0)
        events = self.post("/ask/stream", start_chat=True, progress=True)
        self.assertEqual(events[0][0], "progress")
        self.assertGreater(events[0][1]["verified"], 0)
        key = events[-1][1]["chat_id"]
        self.post(chat_id=key, question="那申请材料呢？")
        turns = self.c.get(f"/api/v1/chats/{key}/turns", headers=self.user).json()
        self.assertEqual(turns["total"], 2)
        stats = self.c.get("/api/v1/dashboard", headers=sign_in(self.c, "admin")).json()["quality"]
        self.assertEqual((stats["failed"], stats["model_errors"]), (1, 1))
        self.assertEqual(stats["answered"] + stats["refused"], 2)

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
        with environment(LLM_API_KEY="configured", LLM_BASE_URL="", QA_ADAPTIVE="0"):
            self.post(status=502)
            failure = self.post("/ask/stream", chat_id=key)
            self.assertEqual([k for k,_ in failure], ["error"])
            self.assertEqual(set(failure[0][1]), {"code","message","request_id"})
        with environment(LEDGER_MODE="fisco"):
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
                with environment(LLM_API_KEY="configured", LLM_BASE_URL=""):
                    self.assertEqual(self.post()["mode"],"refused")
                with connection() as db:
                    db.execute(f"UPDATE docs SET {field}=%s WHERE id=%s",(row[field],row["id"]))

    def test_vectors_and_trials(self):
        with connection() as db:
            if not db.execute("SELECT to_regclass('chunk_vectors') AS t").fetchone()["t"]:
                self.skipTest("该数据库无 pgvector")
            trial = run_trial(db,[self.kb],self.q,group="plain")
            self.assertFalse(trial["citations"][0]["verified"])
            self.assertEqual(run_trial(db,[self.kb],self.q,group="chain")["error"],"VerificationUnavailable")
            with environment(CAMPUS_TEST_SCHEMA=""):
                with self.assertRaises(ValueError):
                    run_trial(db,[self.kb],self.q,group="plain")

    def test_verifier_boundary(self):
        with environment(LEDGER_MODE="fisco"):
            self.post(status=503)
        with connection() as db:
            db.execute("UPDATE docs SET raw='broken' WHERE org_id='student-office'")
        with environment(EMBEDDING_BASE_URL="http://127.0.0.1:1"):
            self.assertEqual(self.post()["mode"], "refused")
