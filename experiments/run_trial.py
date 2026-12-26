"""运行隔离数据集上的实验并保存可复现结果。"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from experiments.core import dataset_cases, ChainUnavailable, InvalidConfig, run_trial
from experiments.plots import build_charts
from experiments.scoring import (
    GROUPS,
    SCENES, V1_SCENES,
    aggregate,
    format_csv,
    rescore_rows,
)


def _resolved_config(args: argparse.Namespace) -> dict[str, Any]:
    config: dict[str, Any] = {}
    if args.config:
        config = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict):
            raise InvalidConfig("配置文件必须是 JSON 对象")
    defaults = {
        "dataset_id": "campus-v1",
        "scenes": list(SCENES),
        "groups": ["plain", "central"],
        "repeats": 1,
        "top_k": 3,
        "seed": 42,
        "warmup": 0,
        "timeout_ms": 0,
    }
    for key, value in defaults.items():
        config.setdefault(key, value)
    if args.dataset_id:
        config["dataset_id"] = args.dataset_id
    if config["dataset_id"] == "campus-v1" and config["scenes"] == list(SCENES):
        config["scenes"] = list(V1_SCENES)
    if args.scenes:
        config["scenes"] = [item.strip() for item in args.scenes.split(",") if item.strip()]
    if args.groups:
        config["groups"] = [item.strip() for item in args.groups.split(",") if item.strip()]
    if args.repeats is not None:
        config["repeats"] = args.repeats
    if args.top_k is not None:
        config["top_k"] = args.top_k
    if args.seed is not None:
        config["seed"] = args.seed
    if args.warmup is not None:
        config["warmup"] = args.warmup
    if args.timeout_ms is not None:
        config["timeout_ms"] = args.timeout_ms
    if args.per_scene is not None:
        config["per_scene"] = args.per_scene
    if args.case_ids:
        config["case_ids"] = [item.strip() for item in args.case_ids.split(",") if item.strip()]
    return config


def main() -> int:
    parser = argparse.ArgumentParser(description="运行 campus-trace 隔离实验（预试或正式测量）")
    parser.add_argument("--config", default=None, help="实验配置 JSON")
    parser.add_argument("--dataset-id", default=None)
    parser.add_argument("--scenes", default=None, help="逗号分隔场景，默认全部")
    parser.add_argument("--groups", default=None, help="逗号分隔实验组，默认 plain,central；chain 需真实链")
    parser.add_argument("--repeats", type=int, default=None)
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--warmup", type=int, default=None, help="每组预热轮数（不计入统计）")
    parser.add_argument("--timeout-ms", type=int, default=None, help="单题生成超时（ms，0 为不限）")
    parser.add_argument("--per-scene", type=int, default=None, help="每个场景只取前 N 题")
    parser.add_argument("--case-ids", default=None, help="逗号分隔 case_id")
    parser.add_argument("--out-dir", required=True, help="输出目录")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    config = _resolved_config(args)
    per_scene = config.pop("per_scene", None)
    case_ids = config.pop("case_ids", None)
    out_dir = Path(args.out_dir)
    try:
        all_cases = dataset_cases(config["dataset_id"])
        result = run_trial(config, cases=all_cases, per_scene=per_scene, case_ids=case_ids)
    except ChainUnavailable as exc:
        print(f"无法运行 C 组：{exc}", file=sys.stderr)
        return 2
    except (InvalidConfig, ValueError, OSError) as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 1

    rows = result["rows"]
    rescored, mismatches = rescore_rows(rows, all_cases)
    metrics = aggregate(rescored, config["scenes"], config["groups"])
    errors = [row for row in rescored if str(row.get("error", "") or "").strip()]
    timeouts = [
        row for row in rescored
        if row.get("timeout") or "TimeoutError" in str(row.get("error", "") or "")
    ]
    models = sorted({str(row.get("model") or "") for row in rescored if row.get("model")})
    ledgers = sorted({str(row.get("ledger") or "") for row in rescored if row.get("ledger")})
    note = (
        f"隔离数据集 {config['dataset_id']} 检索与问答；model={'/'.join(models) or 'none'}；"
        f"ledger={'/'.join(ledgers) or 'none'}；"
        + (
            f"C 组使用真实 FISCO BCOS 实验链（合约 {result['chain']['contract']}，"
            f"群组 {result['chain']['group_id']}/{result['chain']['chain_id']}，"
            f"部署区块 {result['chain']['deployment_block']}），"
            "链不可用或核验失败即中止，不回退本地账本。"
            if result.get("chain")
            else "当前配置未包含 C 组；C 组须在真实 FISCO BCOS 实验链上运行，不补零。"
        )
    )
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "note": note,
        "chain": result.get("chain"),
        "config": {
            **config,
            "per_scene": per_scene,
            "case_ids": case_ids,
        },
        "selected_case_ids": result["selected_case_ids"],
        "total": result["total"],
        "completed": result["completed"],
        "warmup": {
            "planned_rounds": int(config.get("warmup", 0)),
            "completed": result["warmup_completed"],
            "errors": result["warmup_errors"],
        },
        "rows": len(rescored),
        "errors": len(errors),
        "timeouts": len(timeouts),
        "judge_mismatches": mismatches,
        "paired": result.get("paired", []),
        "metrics": metrics,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.csv").write_text(format_csv(rows), encoding="utf-8", newline="")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if result.get("chain"):
        (out_dir / "chain.json").write_text(
            json.dumps(result["chain"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    charts_dir = out_dir / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    groups = [group for group in GROUPS if any(row["group"] == group for row in rescored)]
    for name, content in build_charts(metrics, groups).items():
        (charts_dir / name).write_text(content, encoding="utf-8")
    if not args.quiet:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
