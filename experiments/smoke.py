"""固定样例，仅测试候选片段，不调用模型。"""
import json
from tests.isolation import isolated
from backend.main import session, rows, retrieve, publish

def run(db, ledger):
    key = next(r['id'] for r in rows(db) if r['org']=='学生处')
    def compare(label, expected_version, unfiltered_text):
        for trusted in (False,True):
            hits = retrieve(rows(db),ledger,'奖学金申请条件是什么？',trusted)
            print(label,'校验开启' if trusted else '校验关闭', [h['text'] for h in hits])
            if trusted:
                expected = set() if expected_version is None else {(key, expected_version)}
                actual = {(hit['id'], hit['v']) for hit in hits}
                if actual != expected:
                    raise AssertionError(f'{label}：预期引用 {expected}，实际引用 {actual}')
            elif not any(unfiltered_text in hit['text'] for hit in hits):
                raise AssertionError(f'{label}：对照组未检索到 {unfiltered_text}')

    compare('正常', 1, '10%')
    publish(db,ledger,'奖学金评审办法','学生处','奖学金申请条件调整为前 8%。'.encode(),key=key)
    compare('待审', 1, '8%')
    ledger.review(key,2,'active','校级审核员')
    compare('换版', 2, '8%')
    db.execute('UPDATE docs SET chunks=%s WHERE id=%s AND v=2',
               (json.dumps(['奖学金申请条件调整为前 90%。']),key))
    compare('片段改变', None, '90%')

if __name__ == "__main__":
    with isolated():
        with session(write=True) as (db, ledger):
            run(db, ledger)
