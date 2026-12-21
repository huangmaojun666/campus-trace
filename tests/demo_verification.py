"""从真实 HTTP 路由采集本地示例。临时 schema 自动清理，不写入业务库。"""
import base64
import json
from unittest.mock import patch
from backend.ledger import LedgerUnavailable, LocalLedger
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

    def upload(raw, **extra):
        return request("POST", "/api/documents", publisher, dict(
            title=row["title"], org=row["org"], content=base64.b64encode(raw).decode(), **extra))

    key = upload(row["raw"])["id"]
    base = f"/api/v1/documents/{key}"
    for v in (1, 2):
        if v == 2:
            upload(row["raw"].replace(b"10%", b"8%"), id=key)
            examples["pending_v2"] = request("GET", base+"/versions/2/verification", reviewer)
        request("POST", f"/api/documents/{key}/{v}/review", reviewer, {"action": "active"})
        examples[f"check_v{v}"] = request("GET", f"{base}/versions/{v}/verification", student)
        examples[f"proof_v{v}"] = request("GET", f"{base}/versions/{v}/chunks/2/proof", student)
    examples["events"] = request("GET", base+"/events", student)
    examples["expired_v1"] = request("GET", base+"/versions/1/verification", reviewer)
    with patch.object(LocalLedger, "read", side_effect=LedgerUnavailable):
        failure = client.get(base+"/versions/2/verification", headers=student)
        if failure.status_code != 503:
            raise AssertionError("断链时应返回 HTTP 503")
        examples["simulated_outage"] = {"status": failure.status_code, "body": failure.json()}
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
