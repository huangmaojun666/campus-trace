"""供 V01、检索和隔离实验共用的核验逻辑。"""
from datetime import datetime, timezone
from .ledger import commitment

# D、K、Q、V 与旧版查询必须使用同一套发布身份映射。
ISSUER_JOIN = """ LEFT JOIN users pub ON pub.id=d.author_id AND pub.org_id=d.org_id
                  AND pub.username=d.author AND pub.enabled AND pub.role='publisher' """


def evaluate(row, ledger):
    record = ledger.read(row["id"], row["v"])
    file_hash, merkle, meta = commitment(row, checking=True)
    issuer, reviewed = ledger.identities(row, record)
    status = record["status"]
    approved = reviewed and status in ("active", "expired", "revoked")
    active = (status == "active" and row.get("org_enabled", True)
              and row.get("kb_enabled", ledger.kind == "local")
              and row.get("sync", "confirmed" if ledger.kind == "local" else None) == "confirmed")
    checks = dict(file_ok=file_hash == record["file_hash"], root_ok=bool(merkle) and merkle == record["merkle"],
                  metadata_ok=meta == record["meta_hash"], issuer_ok=issuer, approved=approved)
    reasons = [reason for field, reason in (
        ("file_ok", "file_mismatch"), ("root_ok", "chunk_mismatch"),
        ("metadata_ok", "metadata_mismatch"), ("issuer_ok", "issuer_mismatch"),
        ("approved", "unapproved")) if not checks[field]]
    if not active:
        reasons.append("inactive")
    result = dict(doc_id=row["id"], v=row["v"], ledger=ledger.kind, status=status,
                  eligible=not reasons, reasons=reasons, checked_at=datetime.now(timezone.utc), **checks)
    if ledger.kind == "fisco" and row.get("tx_hash"):
        result["tx_hash"] = row["tx_hash"]
    info = {**{k: row[k] for k in ("title", "org", "author", "created")}, **record,
            "valid": checks["file_ok"] and checks["root_ok"] and checks["metadata_ok"],
            "actual_hash": file_hash, "actual_root": merkle}
    return result, info


def verify_version(row, ledger):
    """供问答模块直接调用。缺失记录和账本故障必须由调用端显式处理。"""
    return evaluate(row, ledger)[0]
