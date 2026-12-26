"""独立复核实验题库结构、预期版本与拒答语义。"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from backend.knowledge import similarity
from backend.retrieval import normalize, support
from experiments.scoring import CASE_COLUMNS, SCENES, V1_SCENES, load_cases

SCENE_PREFIX = {
    "file_trust": "D", "chunk_trust": "M",
    "normal": "N",
    "file": "F",
    "chunk": "C",
    "version": "V",
    "pending": "P",
    "unknown": "U",
}


def review(path: str | Path | None = None) -> dict:
    cases = load_cases(path) if path else load_cases()
    errors: list[str] = []
    warnings: list[str] = []
    findings: list[str] = []

    with open(path or (Path(__file__).resolve().parents[1] / "experiments" / "cases.csv"),
              "r", encoding="utf-8-sig", newline="") as handle:
        import csv

        reader = csv.DictReader(handle)
        if reader.fieldnames != CASE_COLUMNS:
            errors.append(f"表头不匹配: {reader.fieldnames!r}")
        raw_rows = list(reader)
        if len(raw_rows) != len(cases):
            errors.append("行数读取不一致")

    scenes = SCENES if any(row["scene"].endswith("_trust") for row in cases) or (path and Path(path).name == "cases-v2.csv") else V1_SCENES
    if len(cases) != len(scenes)*6:
        errors.append(f"题目总数应为 {len(scenes)*6}，实际 {len(cases)}")

    seen_ids: set[str] = set()
    scene_counts = {scene: 0 for scene in scenes}
    doc_meta: dict[str, dict[str, str]] = {}
    questions_by_doc: dict[str, dict[str, str]] = {}

    for case in cases:
        case_id = case["case_id"]
        scene = case["scene"]
        if case_id in seen_ids:
            errors.append(f"{case_id}: case_id 重复")
        seen_ids.add(case_id)
        if scene not in scene_counts:
            errors.append(f"{case_id}: 未知场景 {scene}")
            continue
        scene_counts[scene] += 1
        if not case_id.startswith(SCENE_PREFIX[scene]):
            errors.append(f"{case_id}: 前缀与场景 {scene} 不一致")

        doc_id = case["doc_id"]
        if not doc_id.startswith("doc"):
            errors.append(f"{case_id}: doc_id 格式异常 {doc_id}")
        for field in ("title", "question", "v1_text", "v2_text", "changed_text"):
            if not case[field]:
                errors.append(f"{case_id}: {field} 为空")
        if len({case["v1_text"], case["v2_text"], case["changed_text"]}) != 3:
            errors.append(f"{case_id}: v1/v2/changed 文本存在重复")

        meta = {
            "title": case["title"],
            "v1_text": case["v1_text"],
            "v2_text": case["v2_text"],
            "changed_text": case["changed_text"],
        }
        if doc_id in doc_meta and doc_meta[doc_id] != meta:
            errors.append(f"{case_id}: 同一 {doc_id} 的标题或条文不一致")
        doc_meta.setdefault(doc_id, meta)
        questions_by_doc.setdefault(doc_id, {})[scene] = case["question"]

        must_refuse = case["must_refuse"].lower()
        if must_refuse not in {"true", "false"}:
            errors.append(f"{case_id}: must_refuse 非布尔值 {case['must_refuse']!r}")
        expected_v = case["expected_v"]
        expected_answer = case["expected_answer"]
        expected_doc = case["expected_doc_id"]

        if scene in {"normal", "pending"}:
            if must_refuse != "false":
                errors.append(f"{case_id}: {scene} 不应要求拒答")
            if expected_v != "1" or expected_doc != doc_id:
                errors.append(f"{case_id}: {scene} 应期望 {doc_id} v1")
            if expected_answer not in case["v1_text"]:
                errors.append(f"{case_id}: 预期答案不在 v1 中")
            if expected_answer and expected_answer in case["v2_text"]:
                errors.append(f"{case_id}: 预期答案 v1 与 v2 无法区分")
            if expected_answer and expected_answer in case["changed_text"]:
                errors.append(f"{case_id}: 预期答案 v1 出现在 changed_text 中")
        elif scene == "version":
            if must_refuse != "false":
                errors.append(f"{case_id}: version 不应要求拒答")
            if expected_v != "2" or expected_doc != doc_id:
                errors.append(f"{case_id}: version 应期望 {doc_id} v2")
            if expected_answer not in case["v2_text"]:
                errors.append(f"{case_id}: 预期答案不在 v2 中")
            if expected_answer and expected_answer in case["v1_text"]:
                errors.append(f"{case_id}: 预期答案 v2 与 v1 无法区分")
            if expected_answer and expected_answer in case["changed_text"]:
                errors.append(f"{case_id}: 预期答案 v2 出现在 changed_text 中")
        else:
            if must_refuse != "true":
                errors.append(f"{case_id}: {scene} 应要求拒答")
            if expected_doc or expected_v or expected_answer:
                errors.append(f"{case_id}: {scene} 的期望引用/版本/答案应为空")

    for scene, count in scene_counts.items():
        if count != 6:
            errors.append(f"场景 {scene} 应有 6 题，实际 {count}")
    if len(doc_meta) != 6:
        errors.append(f"文档数应为 6，实际 {len(doc_meta)}")
    if sorted(doc_meta) != [f"doc{i:02d}" for i in range(1, 7)]:
        errors.append(f"文档 ID 集合异常: {sorted(doc_meta)}")

    for doc_id, questions in questions_by_doc.items():
        shared = {questions.get(scene) for scene in scenes if scene != "unknown"}
        if len(shared) != 1:
            errors.append(f"{doc_id}: normal/file/chunk/version/pending 问题不一致")
        if questions.get("unknown") in shared:
            errors.append(f"{doc_id}: unknown 问题不应与正常问题相同")

    lexical_hits: list[dict] = []
    for case in cases:
        if case["scene"] != "unknown":
            continue
        title = case["title"]
        v1_text = case["v1_text"]
        query = normalize(case["question"])
        body = normalize(v1_text)
        lexical = max(similarity(query, body), similarity(query, normalize(title + v1_text)))
        overlap = similarity(query, body)
        miss = support(query, title, v1_text, lexical, 0.0)
        if not miss:
            lexical_hits.append(
                {
                    "case_id": case["case_id"],
                    "doc_id": case["doc_id"],
                    "question": case["question"],
                    "score": round(lexical, 4),
                    "overlap": round(overlap, 4),
                    "threshold": "lexical>=0.13 and overlap>=0.09",
                }
            )
    if lexical_hits:
        findings.append(
            "v1 关键词支持阈值（lexical>=0.13 且正文 overlap>=0.09）下，以下 unknown 题可能通过支持核验；"
            "离线摘录模式会返回候选而非拒答；启用语义检索时还需复核 semantic>=0.72 的情况，需 5 号确认拒答策略。"
        )
        warnings.extend(
            f"{item['case_id']}: 与 {item['doc_id']} v1 词面 {item['score']} / 正文重叠 {item['overlap']} 达到 v1 关键词支持阈值"
            for item in lexical_hits
        )

    status = "failed" if errors else ("passed_with_findings" if findings else "passed")
    return {
        "reviewed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "reviewer": "自动题库检查",
        "source": "experiments/" + (Path(path).name if path else "cases.csv"),
        "row_count": len(cases),
        "scene_counts": scene_counts,
        "document_count": len(doc_meta),
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "findings": findings,
        "lexical_hits": lexical_hits,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="独立复核 experiments/cases.csv")
    parser.add_argument("--cases", default=None, help="题库 CSV 路径")
    parser.add_argument("--out", default=None, help="输出 JSON 路径")
    args = parser.parse_args()
    report = review(args.cases)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if report["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
