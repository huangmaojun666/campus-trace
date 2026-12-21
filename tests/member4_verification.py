"""合入 4 号知识库和文档模块后，运行 python -m unittest tests.member4_verification。"""
from tests.test_documents import DocumentCase
from tests.isolation import sign_in
from tests.registry_sample import sample


class CombinedFlow(DocumentCase):
    def test_documents_and_proof(self):
        reviewer = sign_in(self.c, "reviewer")
        first = self.upload(sample()["raw"]).json()
        base = f"{self.path}/{first['doc_id']}"
        v1, v2 = [f"{base}/versions/{v}" for v in (1, 2)]

        def approve(path):
            response = self.c.post(path+"/review", headers=reviewer,
                                   json={"action": "approve", "comment": "复核通过"})
            self.assertEqual(response.status_code, 200, response.text)

        def check(path, headers):
            return self.c.get(path+"/verification", headers=headers).json()

        self.assertFalse(check(v1, self.pub)["eligible"])
        approve(v1)
        proof = self.c.get(v1+"/chunks/3/proof", headers=self.stu).json()
        self.assertEqual(proof["root"], first["merkle_root"])
        self.assertTrue(proof["proof_ok"])
        self.assertEqual(self.revise(first["doc_id"]).status_code, 200)
        self.assertTrue(check(v1, self.stu)["eligible"])
        self.assertEqual(self.c.get(v2+"/verification", headers=self.stu).status_code, 404)
        approve(v2)
        self.assertEqual(check(v1, self.pub)["status"], "expired")
        self.assertTrue(check(v2, self.stu)["eligible"])
        self.assertEqual(self.c.get(base+"/events", headers=self.stu).json()["total"], 5)
        self.assertEqual(self.c.patch(self.kb_path+"/"+self.kb, headers=self.pub,
                                      json={"enabled": False}).status_code, 200)
        self.assertFalse(check(v2, self.pub)["eligible"])
        for path in (v2+"/verification", v2+"/chunks/1/proof", base+"/events"):
            self.assertEqual(self.c.get(path, headers=self.stu).status_code, 404)
