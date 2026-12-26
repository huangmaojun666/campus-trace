"""Single-worker local archive. Publish summary last so incomplete writes never look successful."""
import json
import logging
from pathlib import Path
from experiments.scoring import format_csv

ROOT = Path(__file__).resolve().parents[1] / "experiments" / "runs"


def write(path, content):
    staging = path.with_suffix(path.suffix + ".tmp")
    staging.write_text(content, encoding="utf-8", newline="")
    staging.replace(path)


def save(run, result=None):
    folder = ROOT / run["id"]
    folder.mkdir(parents=True, exist_ok=True)
    if run["status"] == "queued":
        config = {**run["config"], "model": run["model"], "source": run["source"]}
        write(folder / "config.json", json.dumps(config, ensure_ascii=False, indent=2))
    summary = {"run": run, "metrics": [], "paired": []}
    if result is not None:
        metrics = result["metrics"]
        summary.update({key: result[key] for key in ("metrics", "paired", "chain", "warmup_completed", "warmup_errors")})
        write(folder / "results.csv", format_csv(result["rows"]))
        write(folder / "metrics.csv", format_csv(metrics, list(metrics[0])))
        write(folder / "samples.json", json.dumps(result["samples"], ensure_ascii=False))
        lines = ["# " + (run["config"]["name"] or run["id"]), "",
                 f'模型 {run["model"]} · {run["total"]} 条 · {run["created_at"]}', "",
                 "正确率分母包含失败记录，耗时仅统计运行成功的记录。", "",
                 "| 方法 | 场景 | 正确 / 全部 | 失败 | 平均耗时 ms |", "|---|---|---|---|---|"]
        for m in metrics:
            n = m["evaluated"] + m["errors"]
            lines.append(f'| {m["group"]} | {m["scene"]} | {m["correct"]}/{n} | {m["errors"]} | {m["mean_ms"] if m["evaluated"] else "—"} |')
        lines.extend(["", "[逐题数据](results.csv) · [参数](config.json) · [指标](metrics.csv)"])
        write(folder / "report.md", "\n".join(lines))
    write(folder / "summary.json", json.dumps(summary, ensure_ascii=False, indent=2))


def restore():
    for path in ROOT.glob("e*/summary.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            run = data["run"]
            if run["id"] != path.parent.name or path.parent.is_symlink():
                continue
            if run["status"] in ("queued", "running"):
                run.update(status="failed", error="服务中断，实验未完成。请复用参数重新运行。")
            elif run["status"] == "succeeded" and not all((path.parent / file).is_file()
                    for file in ("samples.json", "results.csv", "metrics.csv", "config.json")):
                run.update(status="failed", error="存档文件缺失")
            yield data
        except (ValueError, TypeError, KeyError, OSError):
            logging.exception("无法读取实验存档 %s", path.parent.name)
