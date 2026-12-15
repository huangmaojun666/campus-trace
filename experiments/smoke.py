"""固定样例，仅测试候选片段，不调用模型。"""
import json
from tests.isolation import isolated
from backend.main import initialize, seed
from backend.main import session, rows, retrieve, publish

def run(db, ledger):
    key = next(r['id'] for r in rows(db) if r['org']=='学生处')
    def compare(label):
        for trusted in (False,True):
            hits = retrieve(rows(db),ledger,'奖学金申请条件是什么？',trusted)
            print(label,'校验开启' if trusted else '校验关闭', [h['text'] for h in hits])

    compare('正常')
    publish(db,ledger,'奖学金评审办法','学生处','奖学金申请条件调整为前 8%。'.encode(),key=key)
    compare('待审')
    ledger.review(key,2,'active','校级审核员')
    compare('换版')
    db.execute('UPDATE docs SET chunks=%s WHERE id=%s AND v=2',
               (json.dumps(['奖学金申请条件调整为前 90%。']),key))
    compare('片段改变')

if __name__ == "__main__":
    with isolated():
        initialize(seed)
        with session(write=True) as (db, ledger):
            run(db, ledger)
