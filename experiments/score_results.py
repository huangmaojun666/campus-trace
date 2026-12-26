"""重新判分结果 CSV 并输出分组指标。"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from experiments.scoring import (
    aggregate,
    load_cases, CASES_PATH,
    paired_differences,
    parse_results_csv,
    rescore_rows,
)

METRIC_COLUMNS = [
    "group",
    "scene",
    "evaluated",
    "invalid_citations",
    "citation_count",
    "correct",
    "refused",
    "errors",
    "timeouts",
    "mean_ms",
    "p95_ms",
]


def summarize(path: str | Path, cases_path: str | Path | None = None) -> dict:
    rows = parse_results_csv(path)
    cases = load_cases(cases_path) if cases_path else load_cases(CASES_PATH.with_name("cases-v2.csv"))
    rescored, mismatches = rescore_rows(rows, cases)
    metrics = aggregate(rescored)
    errors = [row for row in rescored if str(row.get("error", "") or "").strip()]
    timeouts = [
        row for row in rescored
        if row.get("timeout") or "TimeoutError" in str(row.get("error", "") or "")
    ]
    groups = [group for group in ("plain", "central", "chain")
              if any(row["group"] == group for row in rescored)]
    return {
        "source": str(path),
        "rows": len(rescored),
        "errors": len(errors),
        "timeouts": len(timeouts),
        "mismatches": mismatches,
        "paired": paired_differences(rescored, ("normal",), groups),
        "metrics": metrics,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="读取实验结果 CSV，重新判分并统计指标")
    parser.add_argument("results", help="结果 CSV 路径")
    parser.add_argument("--cases", default=None, help="题库 CSV 路径")
    parser.add_argument("--out", default=None, help="汇总 JSON 输出路径")
    parser.add_argument("--metrics-csv", default=None, help="指标 CSV 输出路径")
    parser.add_argument("--strict", action="store_true", help="发现判分不一致或错误行时返回非零")
    args = parser.parse_args()

    summary = summarize(args.results, args.cases)
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    if args.metrics_csv:
        with open(args.metrics_csv, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=METRIC_COLUMNS, lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(summary["metrics"])
    print(text)
    if args.strict and (summary["mismatches"] or summary["errors"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
