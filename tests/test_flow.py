import base64
import json
import os
from tests.isolation import isolated, sign_in
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import main


class Flow(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated())
        self.enterContext(patch.dict(os.environ,LLM_API_KEY=''))
        self.c = self.enterContext(TestClient(main.app))
        self.publisher = sign_in(self.c, "publisher")
        self.reviewer = sign_in(self.c, "reviewer")
        self.student = sign_in(self.c, "student")
        self.q = '奖学金申请条件是什么？'
        self.key = self.ask()['sources'][0]['id']

    def ask(self,q=None):
        return self.c.post('/api/ask',headers=self.student,json={'question':q or self.q}).json()

    def upload(self):
        return self.c.post('/api/documents',headers=self.publisher,json={'title':'奖学金评审办法','org':'学生处',
            'id':self.key,'content':base64.b64encode('奖学金申请条件调整为排名前 8%。'.encode()).decode()})

    def review(self,action):
        return self.c.post('/api/documents/'+self.key+'/2/review',headers=self.reviewer,json={'action':action})

    def test_rank_and_refusal(self):
        self.assertIn('10%',self.ask()['sources'][0]['text'])
        self.assertFalse(self.ask('火星移民费用')['sources'])

    def test_version(self):
        self.assertEqual(self.upload().json()['v'],2)
        self.assertEqual(self.upload().status_code,400)
        self.assertIn('10%',self.ask()['answer'])
        self.assertEqual(self.review('active').status_code,200)
        self.assertIn('8%',self.ask()['answer'])
        self.assertNotIn('10%',self.ask()['answer'])
        self.assertEqual(self.review('revoked').status_code,200)
        self.assertFalse(self.ask()['sources'])

    def test_reject(self):
        self.upload()
        self.assertEqual(self.review('rejected').status_code,200)
        self.assertEqual(self.review('active').status_code,409)
        self.assertIn('10%',self.ask()['answer'])

    def test_concurrent_updates(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.upload().status_code, range(2)))
        self.assertEqual(sorted(results), [200, 400])

    def test_rollback(self):
        with self.assertRaises(RuntimeError):
            with main.session(write=True) as (db, ledger):
                main.publish(db,ledger,'测试','学生处',b'trial',key=self.key)
                raise RuntimeError('rollback')
        self.assertEqual(self.upload().json()['v'],2)

    def test_chunk_change(self):
        with main.session() as (db,_):
            db.execute('UPDATE docs SET chunks=%s WHERE id=%s',(json.dumps(['奖学金申请条件放宽']),self.key))
        self.assertFalse(self.ask()['sources'])

    def test_file_change(self):
        with main.session() as (db,_):
            db.execute('UPDATE docs SET raw=%s WHERE id=%s',(b'changed',self.key))
        self.assertFalse(self.ask()['sources'])

    def test_metadata_change(self):
        with main.session() as (db,_):
            db.execute("UPDATE docs SET org='其他' WHERE id=%s",(self.key,))
        self.assertFalse(self.ask()['sources'])
