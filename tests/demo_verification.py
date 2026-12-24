"""从真实 HTTP 路由采集本地示例。临时 schema 自动清理，不写入业务库。"""
import json
from tests.environment import environment
from fastapi.testclient import TestClient
from backend.main import app, connection
from tests.isolation import isolated, sign_in
from tests.registry_sample import sample


def run(client):
    publisher, reviewer, student = [sign_in(client, r) for r in ("publisher", "reviewer", "student")]
    row = sample()
    examples = {}

    def request(method, path, headers, body=None):
        r = client.request(method, path, headers=headers, json=body)
        r.raise_for_status()
        return r.json()

    kb = request("GET","/api/v1/knowledge-bases",publisher)["items"][0]["id"]

    def upload(raw, id=None):
        path = "/api/v1/documents" + (f"/{id}/versions" if id else "")
        fields = {"base_v":1} if id else dict(title=row["title"], kb_id=kb)
        result = client.post(path, headers=publisher, data=fields, files={"file":("award.txt",raw)})
        result.raise_for_status()
        return result.json()

    key = upload(row["raw"])["doc_id"]
    base = f"/api/v1/documents/{key}"
    for v in (1, 2):
        if v == 2:
            upload(row["raw"].replace(b"10%", b"8%"), id=key)
            examples["pending_v2"] = request("GET", base+"/versions/2/verification", reviewer)
        request("POST", f"{base}/versions/{v}/review", reviewer, {"action":"approve","comment":"复核"})
        examples[f"check_v{v}"] = request("GET", f"{base}/versions/{v}/verification", student)
        examples[f"proof_v{v}"] = request("GET", f"{base}/versions/{v}/chunks/2/proof", student)
    examples["events"] = request("GET", base+"/events", student)
    examples["expired_v1"] = request("GET", base+"/versions/1/verification", reviewer)
    with environment(LEDGER_MODE="fisco", FISCO_CONTRACT=""):
        failure = client.get(base+"/versions/2/verification", headers=student)
        if failure.status_code != 503:
            raise AssertionError("断链时应返回 HTTP 503")
        examples["unconfigured_chain"] = {"status": failure.status_code, "body": failure.json()}
    with connection() as db:
        db.execute("UPDATE docs SET chunks=replace(chunks, '8%%', '90%%') WHERE id=%s AND v=2", (key,))
    examples["changed"] = request("GET", base+"/versions/2/verification", reviewer)
    examples["changed_proof"] = request("GET", base+"/versions/2/chunks/2/proof", reviewer)
    if (examples["pending_v2"]["eligible"] or not examples["check_v2"]["eligible"]
            or not examples["proof_v2"]["proof_ok"] or examples["changed_proof"]["proof_ok"]
            or examples["changed"]["reasons"] != ["chunk_mismatch"]):
        raise AssertionError("核验结果异常")
    return examples


if __name__ == "__main__":
    with isolated(), TestClient(app) as client:
        print(json.dumps(run(client), ensure_ascii=False, indent=2))
