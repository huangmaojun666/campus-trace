"""从结果 CSV 生成三张 SVG 图：回答与引用、版本切换、响应耗时。"""
from __future__ import annotations

import argparse
import html
import math
from pathlib import Path
from typing import Any

from experiments.scoring import SCENES, aggregate, parse_results_csv

GROUP_LABELS = {
    "plain": "A 普通 RAG",
    "central": "B 数据库校验",
    "chain": "C 联盟链校验",
    "mean": "均值",
    "p95": "P95",
}
GROUP_COLORS = {
    "plain": "#64748b",
    "central": "#0f766e",
    "chain": "#b45309",
    "mean": "#2563eb",
    "p95": "#9333ea",
}
SCENE_LABELS = {
    "normal": "正常",
    "file_trust": "文件存证失信",
    "chunk_trust": "片段存证失信",
    "file": "文件篡改",
    "chunk": "片段篡改",
    "version": "换版",
    "pending": "待审",
    "unknown": "未知",
}


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator * 100, 1) if denominator else 0.0


def _nice_axis_max(maximum: float) -> float:
    if maximum <= 0:
        return 1.0
    exponent = math.floor(math.log10(maximum))
    step = 10 ** exponent
    for multiplier in (1, 2, 2.5, 5, 10):
        candidate = multiplier * step
        if candidate >= maximum * 1.08:
            return candidate
    return 10 * step


def _render_panel(panel: dict[str, Any], x: int, width: int, plot_top: int, plot_bottom: int) -> list[str]:
    categories = panel["categories"]
    series = panel["series"]
    suffix = panel.get("suffix", "")
    if not categories or not series:
        return [
            f'<text x="{x + width / 2}" y="{(plot_top + plot_bottom) / 2}" text-anchor="middle" '
            f'fill="#64748b" font-size="14">无数据</text>'
        ]
    values = [value for item in series for value in item["values"]]
    axis_max = panel.get("max_value") or _nice_axis_max(max(values or [0]))
    label_pad = 20
    chart_top = plot_top + label_pad
    plot_left = x + 52
    plot_right = x + width - 14
    plot_height = plot_bottom - chart_top
    plot_width = plot_right - plot_left
    lines: list[str] = []

    lines.append(
        f'<text x="{x + width / 2}" y="{plot_top - 18}" text-anchor="middle" '
        f'fill="#0f172a" font-size="14" font-weight="600">{_esc(panel.get("title", ""))}</text>'
    )
    for tick in range(5):
        value = axis_max * tick / 4
        y = plot_bottom - plot_height * tick / 4
        lines.append(
            f'<line x1="{plot_left}" y1="{y:.1f}" x2="{plot_right}" y2="{y:.1f}" '
            f'stroke="#e2e8f0" stroke-width="1"/>'
        )
        label = f"{value:.0f}" if axis_max >= 10 else f"{value:.1f}"
        lines.append(
            f'<text x="{plot_left - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#64748b" font-size="11">{_esc(label)}{_esc(suffix)}</text>'
        )
    lines.append(
        f'<line x1="{plot_left}" y1="{plot_bottom}" x2="{plot_right}" y2="{plot_bottom}" '
        f'stroke="#94a3b8" stroke-width="1"/>'
    )

    group_width = plot_width / len(categories)
    series_count = len(series)
    bar_width = min(52.0, group_width * 0.86 / series_count)
    label_font_size = 9 if suffix == "%" else 10
    for index, category in enumerate(categories):
        center = plot_left + group_width * (index + 0.5)
        start = center - bar_width * series_count / 2
        for series_index, item in enumerate(series):
            value = float(item["values"][index])
            height = max(0.0, min(plot_height, value / axis_max * plot_height))
            bar_x = start + series_index * bar_width
            bar_y = plot_bottom - height
            color = item.get("color", GROUP_COLORS.get(item["key"], "#0f766e"))
            lines.append(
                f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_width - 3:.1f}" height="{height:.1f}" '
                f'rx="2" fill="{color}"/>'
            )
            display = item.get("labels", [None] * len(categories))[index]
            if display is None:
                display = f"{value:g}{suffix}"
            label_y = bar_y - 5
            lines.append(
                f'<text x="{bar_x + (bar_width - 3) / 2:.1f}" y="{label_y:.1f}" text-anchor="middle" '
                f'fill="#334155" font-size="{label_font_size}">{_esc(display)}</text>'
            )
        lines.append(
            f'<text x="{center:.1f}" y="{plot_bottom + 20}" text-anchor="middle" '
            f'fill="#334155" font-size="11">{_esc(category)}</text>'
        )
    return lines


def render_svg(
    title: str,
    subtitle: str,
    panels: list[dict[str, Any]],
    legend_keys: list[str],
    *,
    width: int = 1120,
    height: int = 520,
) -> str:
    margin = 28
    gap = 24
    plot_top = 126
    plot_bottom = height - 66
    panel_width = (width - 2 * margin - gap * (len(panels) - 1)) / max(1, len(panels))
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{_esc(title)}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{margin}" y="32" fill="#0f172a" font-size="20" font-weight="700">{_esc(title)}</text>',
        f'<text x="{margin}" y="56" fill="#475569" font-size="12">{_esc(subtitle)}</text>',
    ]
    legend_x = margin
    for key in legend_keys:
        label = GROUP_LABELS.get(key, key)
        lines.append(
            f'<rect x="{legend_x}" y="69" width="12" height="12" rx="2" fill="{GROUP_COLORS.get(key, "#0f766e")}"/>'
        )
        lines.append(
            f'<text x="{legend_x + 17}" y="80" fill="#334155" font-size="12">{_esc(label)}</text>'
        )
        legend_x += 20 + max(78, len(label) * 12)
    for index, panel in enumerate(panels):
        x = margin + index * (panel_width + gap)
        lines.extend(_render_panel(panel, int(x), int(panel_width), plot_top, plot_bottom))
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _scene_series(
    metrics: list[dict[str, Any]],
    scenes: list[str],
    groups: list[str],
    value_fn,
    label_fn=None,
) -> list[dict[str, Any]]:
    series = []
    for group in groups:
        values = []
        labels = []
        for scene in scenes:
            metric = next((m for m in metrics if m["group"] == group and m["scene"] == scene), None)
            value, label = value_fn(metric)
            values.append(value)
            labels.append(label)
        series.append(
            {
                "key": group,
                "name": group,
                "color": GROUP_COLORS.get(group, "#0f766e"),
                "values": values,
                "labels": labels,
            }
        )
    return series


def build_charts(metrics: list[dict[str, Any]], groups: list[str]) -> dict[str, str]:
    scenes = [scene for scene in SCENES if any(m["scene"] == scene for m in metrics)]
    present_groups = [g for g in ("plain", "central", "chain") if g in groups]

    def rate_series(numerator: str, denominator: str):
        def value(metric: dict[str, Any] | None):
            if not metric or not metric[denominator]:
                return 0.0, "—"
            rate = _rate(metric[numerator], metric[denominator])
            return rate, f"{rate:.0f}%"
        return value

    correct_series = _scene_series(metrics, scenes, present_groups, rate_series("correct", "evaluated"))
    invalid_series = _scene_series(metrics, scenes, present_groups, rate_series("invalid_citations", "citation_count"))
    group_label = "/".join({"plain": "A", "central": "B", "chain": "C"}.get(g, g) for g in present_groups)
    answer_svg = render_svg(
        f"回答与引用：{group_label} 分组对照",
        "左：正确率；右：无效引用率（无引用记为 —）；v1 隔离实验，错误与超时不计入正确率分母。",
        [
            {
                "title": "正确率（%）",
                "categories": [SCENE_LABELS.get(s, s) for s in scenes],
                "series": correct_series,
                "max_value": 100,
                "suffix": "%",
            },
            {
                "title": "无效引用率（%）",
                "categories": [SCENE_LABELS.get(s, s) for s in scenes],
                "series": invalid_series,
                "max_value": 100,
                "suffix": "%",
            },
        ],
        present_groups,
        width=1400,
        height=520,
    )

    version_scenes = [scene for scene in ("pending", "version") if scene in scenes]
    version_labels = {"pending": "待审（应引用 V1）", "version": "生效（应引用 V2）"}
    version_series = _scene_series(metrics, version_scenes, present_groups, rate_series("correct", "evaluated"))
    version_svg = render_svg(
        "版本切换：待审与生效场景",
        "正确率要求答案与引用版本同时正确且无冲突版本；待审应引用 V1，审核生效后应引用 V2。",
        [
            {
                "title": "正确率（%）",
                "categories": [version_labels[s] for s in version_scenes],
                "series": version_series,
                "max_value": 100,
                "suffix": "%",
            }
        ],
        present_groups,
        width=760,
        height=460,
    )

    latency_scene = "normal" if "normal" in scenes else (scenes[0] if scenes else "")
    latency_groups = [
        group for group in present_groups
        if any(m["group"] == group and m["scene"] == latency_scene for m in metrics)
    ]
    mean_values = []
    p95_values = []
    mean_labels = []
    p95_labels = []
    for group in latency_groups:
        metric = next((m for m in metrics if m["group"] == group and m["scene"] == latency_scene), None)
        mean_ms = metric["mean_ms"] if metric else None
        p95_ms = metric["p95_ms"] if metric else None
        mean_values.append(mean_ms if mean_ms is not None else 0.0)
        p95_values.append(p95_ms if p95_ms is not None else 0.0)
        mean_labels.append(f"{mean_ms:.1f} ms" if mean_ms is not None else "—")
        p95_labels.append(f"{p95_ms:.1f} ms" if p95_ms is not None else "—")
    latency_series = [
        {
            "key": "mean",
            "name": "均值",
            "color": "#2563eb",
            "values": mean_values,
            "labels": mean_labels,
        },
        {
            "key": "p95",
            "name": "P95",
            "color": "#9333ea",
            "values": p95_values,
            "labels": p95_labels,
        },
    ]
    latency_svg = render_svg(
        "响应耗时：正常问答场景",
        "耗时单位 ms；隔离数据库实测，仅统计成功生成行；错误与超时单列，不按 0 ms 计入。",
        [
            {
                "title": f"耗时（ms，场景：{latency_scene or '无'}）",
                "categories": [GROUP_LABELS.get(g, g) for g in latency_groups],
                "series": latency_series,
                "suffix": " ms",
            }
        ],
        ["mean", "p95"],
        width=760,
        height=460,
    )
    return {
        "answer-citations.svg": answer_svg,
        "version-switch.svg": version_svg,
        "latency.svg": latency_svg,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="从结果 CSV 生成三张 SVG 图")
    parser.add_argument("results", help="结果 CSV 路径")
    parser.add_argument("--out-dir", required=True, help="输出目录")
    args = parser.parse_args()

    rows = parse_results_csv(args.results)
    metrics = aggregate(rows)
    groups = [group for group in ("plain", "central", "chain") if any(row["group"] == group for row in rows)]
    charts = build_charts(metrics, groups)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, content in charts.items():
        (out_dir / name).write_text(content, encoding="utf-8")
        print(out_dir / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
