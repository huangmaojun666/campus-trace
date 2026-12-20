from urllib.parse import unquote

from backend import main
from tests.isolation import sign_in
from tests.test_documents import DocumentCase


class Extras(DocumentCase):
    def test_delete(self):
        admin = sign_in(self.c, "admin")
        path = self.kb_path+"/"+self.kb
        self.assertEqual(self.c.delete(path, headers=self.pub).status_code, 403)
        self.assertEqual(self.c.delete(path, headers=admin).json(), {"ok":True})
        self.assertEqual(self.c.delete(path, headers=admin).status_code, 404)
        other = self.listing(self.stu, org_id="cs")["items"][0]["kb_id"]
        self.assertEqual(self.c.delete(self.kb_path+"/"+other, headers=admin).status_code, 403)
        legacy = self.listing(self.pub)["items"][0]["kb_id"]
        self.assertEqual(self.c.delete(self.kb_path+"/"+legacy, headers=admin).status_code, 409)

    def test_file_and_diff(self):
        reviewer = sign_in(self.c, "reviewer")
        raw = "第一行\r\n前 10%\r\n末行".encode()
        name = "奖学金 申请.txt"
        doc = self.upload(raw, name).json()["doc_id"]
        path = self.path+"/"+doc+"/versions/"
        file = path+"1/file"
        self.assertEqual(self.c.get(file, headers=self.stu).status_code, 404)
        self.c.post(path+"1/review", headers=reviewer,json=dict(action="approve",comment="通过"))
        r = self.c.get(file, headers=self.stu)
        self.assertEqual(r.content, raw)
        self.assertTrue(r.headers["content-type"].startswith("text/plain"))
        self.assertEqual(unquote(r.headers["content-disposition"].split("''")[1]),name)
        self.assertEqual(self.revise(doc,raw=raw.replace(b"10%", b"8%")).status_code,200)
        diff = self.path+"/"+doc+"/diff?from_v=1&to_v="
        self.assertEqual(self.c.get(diff+"2",headers=self.stu).status_code,403)
        self.assertEqual(self.c.get(diff+"1",headers=reviewer).status_code,400)
        self.assertEqual(self.c.get(diff+"3",headers=reviewer).status_code,404)
        self.assertEqual(self.c.get(diff+"2",headers=reviewer).json()["changes"],
                         [dict(line=2,before="前 10%",after="前 8%")])
        with main.connection() as db:
            db.execute("UPDATE docs SET raw='bad' WHERE id=%s AND v=1", (doc,))
        self.assertEqual(self.c.get(file,headers=self.stu).status_code,404)
        self.assertEqual(self.c.get(file,headers=self.pub).status_code,409)
        self.assertEqual(self.c.get(diff+"2",headers=reviewer).status_code,409)
