"""Export only the teaching questions and measured outcomes for the read-only UI."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def records(name):
    with (ROOT / "experiments" / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def export():
    questions = {item["case_id"]: item for item in records("cases.csv")}
    rows = records("formal/evidence-chain/results.csv")
    expected = {(key, group, n) for key in questions for group in ("plain", "central", "chain") for n in range(1, 4)}
    samples = []
    for row in rows:
        key, group, n = row["case_id"], row["group"], int(row["repeat"])
        expected.remove((key, group, n))
        case = questions[key]
        if row["scene"] != case["scene"] or row["expected_answer"] != case["expected_answer"]:
            raise ValueError(f"Case does not match archive: {key}")
        samples.append(dict(id=key, group=group, round=n, answer=row["answer"],
                            ms=float(row["latency_ms"]), refused=row["refused"] == "true",
                            outcome="failed" if row["error"] else "correct" if row["correct"] == "true" else "wrong"))
    if expected or len(samples) != 324:
        raise ValueError("Incomplete batch")
    cases = [dict(id=key, scene=q["scene"], question=q["question"],
                  expected="拒答" if q["must_refuse"] == "true" else q["expected_answer"],
                  original=q["v1_text"], changed=q["changed_text"], revision=q["v2_text"])
             for key, q in questions.items()]
    output = ROOT / "frontend/src/api/admin/formal.json"
    output.write_text(json.dumps(dict(cases=cases, samples=samples), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    export()
