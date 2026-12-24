import hashlib
import io
import unittest
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend import main
from tests.isolation import isolated, sign_in


class DocumentCase(unittest.TestCase):
    path = "/api/v1/documents"
    kb_path = "/api/v1/knowledge-bases"

    def setUp(self):
        self.enterContext(isolated())
        self.c = self.enterContext(TestClient(main.app))
        self.pub = sign_in(self.c, "publisher")
        self.stu = sign_in(self.c, "student")
        self.kb = self.c.post(self.kb_path, headers=self.pub,
            json=dict(name="联调库", category="规章", org_id="student-office")).json()["id"]

    def upload(self, raw=b"first\nsecond", name="policy.txt", headers=None, kb=None):
        return self.c.post(self.path, headers=headers or self.pub,
            data=dict(title=" 校规 ", kb_id=kb or self.kb), files={"file":(name, raw)})

    def revise(self, doc_id, base=1, raw=b"new"):
        return self.c.post(f"{self.path}/{doc_id}/versions", headers=self.pub,
            data=dict(base_v=base), files={"file":("新版.md", raw)})

    def listing(self, headers, **params):
        r = self.c.get(self.path, params=params, headers=headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()


class Documents(DocumentCase):
    def test_upload_and_history(self):
        r = self.upload()
        self.assertEqual(r.status_code, 200, r.text)
        first = r.json()
        key = first["doc_id"]
        self.assertEqual((first["title"],first["status"],first["sync"]), ("校规","pending","confirmed"))
        self.assertEqual(first["file_hash"], hashlib.sha256(b"first\nsecond").hexdigest())
        versions = f"{self.path}/{key}/versions"
        self.assertEqual(self.c.get(versions, headers=self.stu).status_code, 403)
        self.assertEqual(self.c.get(versions+"/1", headers=self.stu).status_code, 404)
        self.assertEqual(self.c.get(versions+"/1", headers=self.pub).json(),
                         dict(version=first, text="first\nsecond", chunk_count=2))
        self.assertEqual(self.c.get(versions, headers=self.pub).json()["items"], [first])
        self.assertFalse(self.listing(self.stu, kb_id=self.kb)["total"])
        self.assertEqual(self.listing(self.pub, q="校规", status="pending")["items"],
                         [dict(id=key,kb_id=self.kb,title="校规",org_id="student-office",latest_v=1)])
        self.assertEqual(self.revise(key).status_code, 409)
        paths = self.c.get("/openapi.json").json()["paths"]
        self.assertTrue(all(path.startswith("/api/v1/") for path in paths))
        self.assertIn("/api/v1/documents/{doc_id}/versions/{v}/review", paths)

    def test_preview_summary_and_queue(self):
        first = self.upload().json()
        key = first["doc_id"]
        before = self.listing(self.pub)["total"]
        preview = self.c.post(self.path+"/preview", headers=self.pub, data={"doc_id": key},
                              files={"file": ("demo.txt", b"first\nsecond")}).json()
        self.assertEqual(preview["duplicate"]["v"], 1)
        self.assertEqual(preview["chunks"], preview["previous"])
        self.assertEqual(self.listing(self.pub)["total"], before)
        page = self.listing(self.pub, summary=True, status="pending")
        self.assertEqual(page["items"][0]["summary"][0]["v"], 1)
        self.assertNotIn("summary", self.listing(self.stu, summary=True)["items"][0])
        queue = self.c.get(self.path+"/queue", headers=sign_in(self.c, "reviewer")).json()
        self.assertEqual(queue["pending"], 1)

    def test_parallel_revisions(self):
        old = self.listing(self.pub)["items"][0]
        key = old["id"]
        self.assertEqual(self.revise(key, 5).status_code, 409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.revise(key), range(2)))
        self.assertEqual(sorted(r.status_code for r in responses), [200,409])
        for status in ("pending","active"):
            self.assertEqual(self.listing(self.pub, status=status)["items"], [dict(old,latest_v=2)])
        self.assertEqual(self.listing(self.stu, kb_id=old["kb_id"])["items"], [old])
        self.assertEqual(self.listing(self.stu, status="pending")["total"], 0)
        history = self.c.get(f"{self.path}/{key}/versions?size=1", headers=self.pub).json()
        self.assertEqual((history["total"],history["items"][0]["v"]), (2,2))
        self.assertEqual(self.c.get(f"{self.path}/{key}/versions/2", headers=self.stu).status_code, 404)

    def test_limits_and_access(self):
        other = self.listing(self.stu, org_id="cs")["items"][0]
        self.assertEqual(self.upload(headers=self.stu).status_code, 403)
        self.assertEqual(self.upload(kb=other["kb_id"]).status_code, 403)
        self.assertEqual(self.revise(other["id"]).status_code, 403)
        self.assertEqual(self.revise("unknown").status_code, 404)
        self.assertEqual(self.upload(b"bad","exe.exe").status_code, 415)
        self.assertEqual(self.upload(b"X"*(2*1024*1024+1)).status_code, 413)
        for raw,name in [(b"", "a.txt"), (b"\xff","b.md"), (b"bad","a.docx")]:
            self.assertEqual(self.upload(raw, name).status_code, 422)
        self.c.patch(self.kb_path+"/"+self.kb, headers=self.pub, json=dict(enabled=False))
        self.assertEqual(self.upload().status_code, 409)
        self.assertEqual(self.listing(self.pub,kb_id=self.kb)["total"], 0)

    def test_docx(self):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", """<w:document
                xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                <w:body><w:p><w:r><w:t>测试</w:t></w:r></w:p></w:body></w:document>""")
        r = self.upload(buf.getvalue(), "例.docx")
        self.assertEqual(r.status_code, 200, r.text)
        path = self.path+"/"+r.json()["doc_id"]+"/versions/1"
        self.assertEqual(self.c.get(path, headers=self.pub).json()["text"], "测试")

    def test_text_pdf_and_blank_page(self):
        writer = PdfWriter()
        page = writer.add_blank_page(width=300,height=200)
        blank = io.BytesIO()
        writer.write(blank)
        self.assertEqual(self.upload(blank.getvalue(), "blank.pdf").status_code,422)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"):font})
        content = DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 12 100 Td (Scholarship 10%) Tj ET")
        page[NameObject("/Contents")] = content
        buf = io.BytesIO()
        writer.write(buf)
        r = self.upload(buf.getvalue(),"policy.pdf")
        self.assertEqual(r.status_code,200,r.text)
        path = self.path+"/"+r.json()["doc_id"]+"/versions/1"
        self.assertIn("Scholarship 10%", self.c.get(path,headers=self.pub).json()["text"])
        binary = self.c.get(path+"/file",headers=self.pub)
        self.assertEqual(binary.headers["content-type"], "application/pdf")
        self.assertEqual(binary.content, buf.getvalue())
