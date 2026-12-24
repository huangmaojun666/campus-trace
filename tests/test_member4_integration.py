from backend import main
from tests.isolation import sign_in
from tests.registry_sample import sample
from tests.test_documents import DocumentCase


class IntegratedFlow(DocumentCase):
    def test_disabled_publisher_and_repeat_upgrade(self):
        raw = sample()["raw"]
        key = self.upload(raw).json()["doc_id"]
        path = f"{self.path}/{key}/versions/1"
        reviewer = sign_in(self.c, "reviewer")
        self.assertEqual(self.c.post(path + "/review", headers=reviewer,
                                     json={"action": "approve", "comment": "ok"}).status_code, 200)
        chat = self.c.post("/api/v1/chats", headers=self.stu,
                           json=dict(kb_ids=[self.kb], title="校规")).json()["id"]
        query = dict(kb_ids=[self.kb], chat_id=chat, question="学年成绩排名专业前")

        def ask():
            return self.c.post("/api/v1/ask", headers=self.stu, json=query).json()

        self.assertIn("10%", ask()["answer"])
        with main.connection() as db:
            vector = db.execute("SELECT to_regclass('chunk_vectors') AS t").fetchone()["t"]
            if vector:
                db.execute("""INSERT INTO chunk_vectors(doc_id,v,chunk,model,revision,dim,content_hash,embedding)
                    VALUES(%s,1,1,'fixture','1',2,'sample','[1,0]')""", (key,))
        main.initialize()
        main.initialize()
        with main.connection() as db:
            if vector:
                self.assertEqual(db.execute("SELECT count(*) AS n FROM chunk_vectors WHERE doc_id=%s",
                                            (key,)).fetchone()["n"], 1)
            db.execute("UPDATE users SET enabled=false WHERE id='publisher'")
        self.assertEqual(self.listing(self.stu, kb_id=self.kb)["total"], 0)
        self.assertEqual(self.c.get(self.kb_path+"/"+self.kb, headers=self.stu).json()["document_count"], 0)
        self.assertEqual(self.c.get(path+"/file", headers=self.stu).status_code, 404)
        turns = self.c.get(f"/api/v1/chats/{chat}/turns", headers=self.stu).json()
        self.assertEqual(turns["total"], 1)
        self.assertEqual(turns["items"][0]["result"]["sources"][0]["text"], "")
        self.assertEqual(ask()["mode"], "refused")
