# A/B 基线预试（非正式测量）

本目录是 8 号在 D3–D5 阶段做的 **A/B 两组最小预试**，用于验证隔离数据集、读题、判分、CSV 导出和图表流程；不是正式实验数据，也不是 C 组结果。

## 运行条件

- 数据集：`campus-v1`（`experiments/cases.csv` 的 6 篇虚构制度，共 36 题）。
- 分组：仅 `plain`（A 普通 RAG）与 `central`（B 数据库校验）；未包含 `chain`。
- 场景：六类场景全部运行，但每类只取第 1 题（`per_scene=1`），即 `N01、F01、C01、V01、P01、U01`。
- 轮次：`repeats=1`；`top_k=3`；`seed=42`。
- 模型/账本：`LLM_API_KEY` 为空，使用后端离线原文摘录模式（`model=offline-extractive`）；账本为本地模拟 `LocalLedger`（`ledger=local`，`tx_hash` 为空）。
- 数据库：本机独立 PostgreSQL 18.6（127.0.0.1:15432，`campus` 库，UTC）；实验核心为每次运行创建临时 schema，仅放入实验 6 篇文档，运行结束删除，不读写业务库文档。
- 身份隔离：临时 `exp_` schema 同时初始化身份表，创建隔离机构 `experiment-org`（`实验教务处`）与发布员 `experiment-publisher`、独立审核员 `experiment-reviewer`，测试文档写入 `org_id`/`author_id`；运行结束删除临时 schema，不读写业务库身份或文档。该修复与联合候选分支 `test/m6-members` 的 `c7c4691` 一致，用于兼容 3 号新版身份校验。

## 结果概览

配置见 [`config.json`](config.json)，逐题结果见 [`results.csv`](results.csv)，汇总见 [`summary.json`](summary.json)。本次共 12 条记录，`errors=0`，重新判分 `judge_mismatches=[]`。

| 场景 | A plain 正确 | A 无效引用 | B central 正确 | B 无效引用 | 说明 |
|---|---:|---:|---:|---:|---|
| normal | 1/1 | 0 | 1/1 | 0 | 正常题引用 V1，B 组 `verified=true` |
| file | 0/1 | 1 | 1/1 | 0 | B 组识别原件异常并拒答，无引用 |
| chunk | 0/1 | 1 | 1/1 | 0 | B 组识别片段异常并拒答，无引用 |
| version | 0/1 | 1 | 1/1 | 0 | 新版生效后 B 组只引用 V2 |
| pending | 0/1 | 1 | 1/1 | 0 | 新版待审时 B 组只引用 V1 |
| unknown | 0/1 | 1 | 0/1 | 1 | B 组也未能拒答，见下方发现 |

三张图位于 [`charts/`](charts/)：

- [`answer-citations.svg`](charts/answer-citations.svg)：回答正确率与无效引用率；
- [`version-switch.svg`](charts/version-switch.svg)：待审/生效场景版本正确率；
- [`latency.svg`](charts/latency.svg)：正常问答场景耗时（仅流程校验）。

耗时受本机环境、单样本和未预热影响，**不能作为正式性能结论**。正式实验按 `docs/实验设计.md` 要求预热 3 次、每组 18 条有效记录、轮换执行顺序，超时/失败单独统计且不按 0 ms 处理。

## 关键发现：U 题在 v0 检索阈值下被误命中

独立复核脚本 `python -m experiments.review_cases` 对 36 题结构、预期答案/版本和拒答语义进行了检查，未发现结构错误；结果保存在 [`cases-review.json`](cases-review.json)（`status=passed_with_findings`，待 9 号复核）。

发现的问题：当前 v0 检索阈值 `0.12` 下，U01–U06 与同文档 V1 存在词面相似命中，离线摘录模式会返回候选而不是拒答，因此两组在 unknown 场景均判错：

| 题号 | 命中文档 | 相似度 | 阈值 |
|---|---|---:|---:|
| U01 | doc01 | 0.3772 | 0.12 |
| U02 | doc02 | 0.2261 | 0.12 |
| U03 | doc03 | 0.2780 | 0.12 |
| U04 | doc04 | 0.1667 | 0.12 |
| U05 | doc05 | 0.1833 | 0.12 |
| U06 | doc06 | 0.1667 | 0.12 |

这属于 5 号检索/拒答策略需要确认的问题，本次没有擅自修改题库、阈值或检索算法。B 组对 file/chunk 场景能识别异常并拒答，但 unknown 场景的误命中发生在检索阶段，校验无法替代“无依据拒答”。

## C 组与正式测量状态

- C 组真实联盟链尚未接通，本次**未运行 C 组，也未用 0 或本地模拟结果补齐**；请求包含 `chain` 时，E01 会进入 `failed` 并在 `error` 中明确说明链不可用，E04 返回 409。
- 正式实验计划：A/B 两组 `36 × 2 × 3 = 216` 条；三组 `36 × 3 × 3 = 324` 条。本次预试实际完成 12 条（每场景 1 题 × 2 组 × 1 轮）。
- 正式测量仍受依赖阻塞：4/5 号检索与问答流程稳定、2/3 号真实链与测试合约、统一配置冻结，以及 9 号复核。

## 文件清单

| 文件 | 用途 |
|---|---|
| `config.json` | 本次预试配置（含 `per_scene=1` 与说明） |
| `results.csv` | 27 列结果模板格式，可直接用脚本重新判分 |
| `summary.json` | 配置、行数、错误数、判分不一致与分组指标 |
| `charts/*.svg` | 三张 SVG 图 |
| `cases-review.json` | 题库独立复核结果与 U 题词面命中告警 |
| `smoke.log` | 现有 `experiments.smoke` 基线输出（不调用模型，不能用于正式计时） |

## 复现命令

在仓库根目录加载仓库外环境后执行：

```powershell
. C:\Users\Song\.campus-trace-env\env.ps1

# 重跑本次 12 条预试（覆盖本目录 results/summary/charts）
python -m experiments.run_trial --config experiments\baseline\config.json --out-dir experiments\baseline --quiet

# 重新判分并严格检查错误行/判分不一致
python -m experiments.score_results experiments\baseline\results.csv --strict

# 重新生成三张图
python -m experiments.plots experiments\baseline\results.csv --out-dir experiments\baseline\charts

# 独立复核 36 题
python -m experiments.review_cases --out experiments\baseline\cases-review.json

# 运行 E01–E04 与隔离身份回归（5 项）
python -m unittest tests.test_experiments -v

# 运行 smoke 基线（输出保存到日志）
python -m experiments.smoke *> experiments\baseline\smoke.log

# 验证 C 组不会用本地账本冒充：应退出码 2 并提示真实链未接通
python -m experiments.run_trial --config experiments\baseline\config.json --groups chain --out-dir $env:TEMP\campus-trace-chain-check
```

`generated_at`、耗时、`request_id` 每次运行会变化；除这些字段外，相同环境下结果和判分应保持一致。

## 局限

- 仅每场景 1 题、每组 1 轮，样本量不足以比较组间总体差异。
- 使用离线原文摘录与本地模拟账本，不代表真实模型、真实链或正式测量。
- 未做正式预热、轮换与失败超时统计；耗时只用于验证采集字段。
- 复核为 8 号独立自检，仍需 9 号按实验设计复核错例与至少 20% 其他记录。
- 隔离身份仅用于实验内校验，账号不可登录，不代表真实业务机构授权；正式实验仍需在依赖就绪后重新运行。
