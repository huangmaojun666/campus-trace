"""读题、判分与统计工具；供离线脚本和后端实验接口共用。"""
from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "experiments" / "cases.csv"
RESULTS_TEMPLATE_PATH = ROOT / "experiments" / "results-template.csv"

CASE_COLUMNS = [
    "case_id",
    "scene",
    "doc_id",
    "title",
    "question",
    "v1_text",
    "v2_text",
    "changed_text",
    "expected_doc_id",
    "expected_v",
    "expected_answer",
    "must_refuse",
]

V1_SCENES = ("normal", "file", "chunk", "version", "pending", "unknown")
SCENES = V1_SCENES + ("file_trust", "chunk_trust")
GROUPS = ("plain", "central", "chain")


def result_columns() -> list[str]:
    return RESULTS_TEMPLATE_PATH.read_text(encoding="utf-8-sig").strip().split(",")


def load_cases(path: str | Path = CASES_PATH) -> list[dict[str, str]]:
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != CASE_COLUMNS:
            raise ValueError(f"题库列不匹配: {reader.fieldnames!r}")
        return [{key: (value or "").strip() for key, value in row.items()} for row in reader]


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def parse_citations(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return value
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    parsed = json.loads(text)
    if not isinstance(parsed, list):
        raise ValueError("citations 必须是 JSON 数组")
    return parsed


def citation_is_valid(case: dict[str, Any], citation: dict[str, Any]) -> bool:
    if as_bool(case.get("must_refuse")):
        return False
    if case.get("scene") in {"file", "chunk", "file_trust", "chunk_trust"}:
        return False
    expected_doc = case.get("expected_doc_id", "")
    if not expected_doc or citation.get("doc_id") != expected_doc:
        return False
    expected_v = str(case.get("expected_v", "")).strip()
    if expected_v and str(citation.get("v", "")) != expected_v:
        return False
    return True


def judge(
    case: dict[str, Any],
    answer: str,
    citations: list[dict[str, Any]],
    refused: bool,
) -> dict[str, Any]:
    answer_text = answer or ""
    citation_count = len(citations)
    invalid_citations = sum(0 if citation_is_valid(case, item) else 1 for item in citations)
    refused = bool(refused)

    if as_bool(case.get("must_refuse")):
        correct = refused and citation_count == 0
    else:
        expected_doc = case.get("expected_doc_id", "")
        expected_v = str(case.get("expected_v", "")).strip()
        expected_answer = case.get("expected_answer", "")
        has_expected_citation = any(
            item.get("doc_id") == expected_doc
            and (not expected_v or str(item.get("v", "")) == expected_v)
            for item in citations
        )
        correct = (
            not refused
            and bool(expected_answer)
            and expected_answer in answer_text
            and has_expected_citation
            and invalid_citations == 0
        )

    return {
        "refused": refused,
        "citation_count": citation_count,
        "invalid_citations": invalid_citations,
        "correct": correct,
    }


def expected_text(case: dict[str, Any]) -> str:
    if as_bool(case.get("must_refuse")):
        return "应拒答"
    return case.get("expected_answer", "")


def aggregate(
    rows: Iterable[dict[str, Any]],
    scenes: Iterable[str] | None = None,
    groups: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    rows = list(rows)
    scene_order = list(scenes) if scenes is not None else [s for s in SCENES if any(r["scene"] == s for r in rows)]
    group_order = list(groups) if groups is not None else [g for g in GROUPS if any(r["group"] == g for r in rows)]

    metrics: list[dict[str, Any]] = []
    for scene in scene_order:
        for group in group_order:
            all_rows = [
                row
                for row in rows
                if row.get("scene") == scene and row.get("group") == group
            ]
            if not all_rows:
                continue
            selected = [
                row for row in all_rows if not str(row.get("error", "") or "").strip()
            ]
            errors = len(all_rows) - len(selected)
            timeouts = sum(
                1 for row in all_rows
                if as_bool(row.get("timeout"))
                or "TimeoutError" in str(row.get("error", "") or "")
            )
            if not selected:
                metrics.append(
                    {
                        "group": group,
                        "scene": scene,
                        "evaluated": 0,
                        "invalid_citations": 0,
                        "citation_count": 0,
                        "correct": 0,
                        "refused": 0,
                        "mean_ms": None,
                        "p95_ms": None,
                        "errors": errors,
                        "timeouts": timeouts,
                    }
                )
                continue
            latencies = sorted(float(row.get("latency_ms", 0) or 0) for row in selected)
            count = len(selected)
            metrics.append(
                {
                    "group": group,
                    "scene": scene,
                    "evaluated": count,
                    "invalid_citations": sum(int(row.get("invalid_citations", 0) or 0) for row in selected),
                    "citation_count": sum(int(row.get("citation_count", 0) or 0) for row in selected),
                    "correct": sum(1 for row in selected if as_bool(row.get("correct"))),
                    "refused": sum(1 for row in selected if as_bool(row.get("refused"))),
                    "mean_ms": round(sum(latencies) / count, 3),
                    "p95_ms": round(latencies[max(0, math.ceil(count * 0.95) - 1)], 3),
                    "errors": errors,
                    "timeouts": timeouts,
                }
            )
    return metrics


def paired_differences(
    rows: Iterable[dict[str, Any]],
    scenes: Iterable[str] = ("normal",),
    groups: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    valid = [
        row for row in rows
        if not str(row.get("error", "") or "").strip()
    ]
    group_order = list(groups) if groups is not None else [g for g in GROUPS if any(r["group"] == g for r in valid)]
    results: list[dict[str, Any]] = []
    for scene in scenes:
        for base_group, treatment_group in zip(group_order, group_order[1:]):
            base = {
                (row["case_id"], int(row["repeat"])): float(row.get("latency_ms", 0) or 0)
                for row in valid
                if row["scene"] == scene and row["group"] == base_group
            }
            treatment = {
                (row["case_id"], int(row["repeat"])): float(row.get("latency_ms", 0) or 0)
                for row in valid
                if row["scene"] == scene and row["group"] == treatment_group
            }
            common = sorted(set(base) & set(treatment))
            if not common:
                continue
            differences = [treatment[key] - base[key] for key in common]
            results.append(
                {
                    "scene": scene,
                    "base_group": base_group,
                    "treatment_group": treatment_group,
                    "pairs": len(common),
                    "mean_diff_ms": round(sum(differences) / len(differences), 3),
                }
            )
    return results


def _csv_value(key: str, value: Any) -> str:
    if key in {"citations", "checks", "candidates", "encoder"}:
        return json.dumps(value or [], ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, float):
        return str(round(value, 3))
    return str(value)


def format_csv(rows: Iterable[dict[str, Any]], columns: list[str] | None = None) -> str:
    columns = columns or result_columns()
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_csv_value(column, row.get(column, "")) for column in columns])
    return output.getvalue()


def write_results_csv(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    Path(path).write_text(format_csv(rows), encoding="utf-8", newline="")


def parse_results_csv(path: str | Path) -> list[dict[str, Any]]:
    columns = result_columns()
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != columns:
            raise ValueError(f"结果 CSV 列不匹配: {reader.fieldnames!r}")
        parsed: list[dict[str, Any]] = []
        for raw in reader:
            row: dict[str, Any] = dict(raw)
            for key in ("must_refuse", "refused", "correct", "timeout"):
                row[key] = as_bool(row.get(key))
            for key in ("citations", "checks", "candidates", "encoder"):
                text = str(row.get(key, "") or "").strip()
                if not text:
                    row[key] = [] if key != "encoder" else []
                else:
                    parsed_value = json.loads(text)
                    row[key] = parsed_value
            for key in ("repeat", "seed", "top_k", "retrieved", "invalid_citations", "citation_count"):
                text = str(row.get(key, "") or "").strip()
                row[key] = int(text) if text else 0
            for key in ("expected_v",):
                text = str(row.get(key, "") or "").strip()
                row[key] = int(text) if text else ""
            for key in ("latency_ms", "verify_ms"):
                text = str(row.get(key, "") or "").strip()
                row[key] = float(text) if text else 0.0
            parsed.append(row)
    return parsed


def rescore_rows(
    rows: Iterable[dict[str, Any]],
    cases: Iterable[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    case_map = {case["case_id"]: case for case in (cases or load_cases(CASES_PATH.with_name("cases-v2.csv")))}
    rescored: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    for row in rows:
        case = case_map.get(row["case_id"])
        if case is None:
            raise ValueError(f"结果中存在未知 case_id: {row['case_id']}")
        citations = parse_citations(row.get("citations"))
        judged = judge(case, row.get("answer", ""), citations, as_bool(row.get("refused")))
        updated = dict(row)
        updated.update(judged)
        rescored.append(updated)
        differences = {}
        if "correct" in row and as_bool(row.get("correct")) != judged["correct"]:
            differences["correct"] = {"stored": as_bool(row.get("correct")), "recomputed": judged["correct"]}
        if "invalid_citations" in row and int(row.get("invalid_citations", 0)) != judged["invalid_citations"]:
            differences["invalid_citations"] = {
                "stored": int(row.get("invalid_citations", 0)),
                "recomputed": judged["invalid_citations"],
            }
        if "citation_count" in row and int(row.get("citation_count", 0)) != judged["citation_count"]:
            differences["citation_count"] = {
                "stored": int(row.get("citation_count", 0)),
                "recomputed": judged["citation_count"],
            }
        if differences:
            mismatches.append({"case_id": row["case_id"], "group": row.get("group"), "repeat": row.get("repeat"), "differences": differences})
    return rescored, mismatches
