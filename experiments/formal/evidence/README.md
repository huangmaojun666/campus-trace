# 正式实验证据

本目录保存正式 A/B 测量输出（`config.json`，216 条 + 6 次丢弃预热）。C 组真实链与三段文件 Merkle 证据以及 A/B/C 三组 324 条正式结果已生成，见 [`../evidence-chain/README.md`](../evidence-chain/README.md)；未用预试、离线摘录或本地账本填充 C 组结果。

## 已生成文件（A/B）

> 本目录的 `config.json`、`summary.json` 与 `charts/*.svg` 为 A/B 历史批次冻结产物，保留批次当时“C 组未接通”的原始说明；C 组真实链已接通，三组 324 条正式结果见 [`../evidence-chain/`](../evidence-chain/README.md)。

- `results.csv`：32 列逐题逐轮结果，216 行（36 题 × 2 组 × 3 轮）；`plain` version/pending 共 36 条 `ModelFailure`，0 超时。
- `summary.json`：配置、错误/超时、预热（6/6 完成、0 错误）、normal 配对差（18 对，`mean_diff_ms=-2.83`）与 12 个 `group × scene` 指标。
- `score-summary.json`、`metrics.csv`：严格重判结果（`mismatches=[]`，`errors=36`）；`--strict` 因错误行返回 1，非判分不一致。
- `cases-review.json`：题库独立复核结果（`status=passed`，无结构错误/警告；9 号复核已通过）。
- `charts/*.svg`：`answer-citations.svg`、`version-switch.svg`、`latency.svg`。
- `run-metadata.md`：代码提交、模型/权重哈希、PostgreSQL/pgvector、运行时间、错误汇总与复核状态。

## C 组与三组结果

- 三组 324 条（`config.chain.json`，另 9 次丢弃预热）结果、C 组真实链回执、链检查/复检与 `merkle-proof.json` 见 [`../evidence-chain/`](../evidence-chain/README.md)。
- A/B 历史批次保留在本目录，未被三组结果覆盖；A/B 与 A/B/C 两批结果均已完成 9 号复核。

## 9 号复核

正式 A/B 结果已由 8 号独立自检结构、计数、字段、分组与轮次；9 号复核已通过（按已复核处理），覆盖 A/B 216 条与全部 36 条错误记录，并已核对 `run-metadata.md`、严格重判与题库复核结果。A/B/C 三组复核见 [`../evidence-chain/run-metadata.md`](../evidence-chain/run-metadata.md)。

## 错误摘要

36 条错误全部为 `plain` 组 `version`（18 条）和 `pending`（18 条）的 `ModelFailure`：plain 组不过滤版本/状态，V/P 场景同时检索到 v1/v2 冲突来源；模型输出未带 `[n]` 引用，未通过 `backend.rag.grounded()` 校验。错误行保留在 `results.csv`，不计入均值/P95，正确率分母只计成功行；9 号复核已按全部错误记录复核通过。抽样复现 V01/P01 的 plain 原始输出均为“前8%”且无引用。
