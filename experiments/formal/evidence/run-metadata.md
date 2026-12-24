# 正式 A/B 实验运行元数据

## 批次信息

- 实验类型：正式 A/B 测量（A `plain`、B `central`）
- 配置：`experiments/formal/config.json`
- 代码提交：`8622f3d2886165dd7115095fe60a12dfadbd8fd8`
- 题库：`experiments/cases.csv`，SHA-256 `6ebba9819006eb0a450ca3b46a09edd72d77c0e55ece496d182a3233aa4fc01f`
- 操作人：8 号成员
- 开始时间（UTC）：`2026-12-22T11:25:10Z`
- 结束时间（UTC）：`2026-12-22T11:29:13Z`
- 执行命令：

```powershell
. C:\Users\Song\.campus-trace-env\env-models.ps1
python -B -m experiments.run_trial --config experiments\formal\config.json --out-dir experiments\formal\evidence --quiet
```

本次批次使用正式配置与上述代码提交运行；批次期间未修改检索、生成、判分、配置或题库。

## 运行环境

- 模型服务：`http://127.0.0.1:18085/v1`（不含密钥；`LLM_API_KEY=local` 仅用于本机无鉴权服务）
- 嵌入模型：`BAAI/bge-small-zh-v1.5`
  - revision：`7999e1d3359715c523056ef9478215996d62a620`
  - 维度：`512`
  - `model.safetensors` SHA-256：`354763b9b1357bc9c44f62c6be2276321081ed2567773608c0d0785b61d5a026`
- 生成模型：`Qwen/Qwen2.5-0.5B-Instruct`
  - 本地权重，未设置独立 revision
  - `model.safetensors` SHA-256：`fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe`
- PostgreSQL：`PostgreSQL 18.6 on x86_64-windows, compiled by msvc-19.44.35228, 64-bit`
- pgvector：`0.8.1`（`default_version=0.8.1`，`installed_version=0.8.1`）
- 账本模式：`LEDGER_MODE=local`
- 链配置：本次 A/B 配置不含 `chain`，无链群组、合约地址或区块号；未使用 `fisco`，也未用 `local` 冒充链上结果
- 隔离方式：每次运行创建临时 `exp_*` schema，仅含实验 6 篇文档与隔离身份，运行结束删除

## 结果与校验汇总

- 记录总数：`rows=216`、`total=216`、`completed=216`（36 题 × 2 组 × 3 轮，`repeat` 覆盖 1–3）
- CSV：32 列，与 `experiments/results-template.csv` 一致
- 预热：`planned_rounds=3`、`completed=6`、`errors=0`；预热结果未进入 `results.csv` 或统计
- 错误/超时：`errors=36`、`timeouts=0`
- 判分不一致：`judge_mismatches=[]`
- 严格重判：`score-summary.json` 中 `mismatches=[]`、`errors=36`；`experiments.score_results --strict` 因存在错误行返回退出码 1，非判分不一致
- 题库复核：`cases-review.json` 中 `status=passed`，`errors=[]`、`warnings=[]`、`findings=[]`、`lexical_hits=[]`
- 图表：`charts/answer-citations.svg`、`charts/version-switch.svg`、`charts/latency.svg`
- 配对差：normal 场景 `plain → central`，`pairs=18`，`mean_diff_ms=-2.83`

## 分组结果摘要

| 场景 | A plain 正确/评估 | A 无效引用 | A 耗时 mean/p95 (ms) | B central 正确/评估 | B 无效引用 | B 耗时 mean/p95 (ms) | 错误/超时 |
|---|---:|---:|---:|---:|---:|---:|---:|
| normal | 18/18 | 0 | 1426.778 / 2483.930 | 18/18 | 0 | 1423.947 / 2506.771 | 0/0 |
| file | 0/18 | 18 | 1428.428 / 2533.805 | 18/18 | 0 | 44.529 / 58.036 | 0/0 |
| chunk | 0/18 | 18 | 1468.153 / 2484.231 | 18/18 | 0 | 47.405 / 63.480 | 0/0 |
| version | 0/0 | 0 | — | 18/18 | 0 | 1408.434 / 2464.285 | A 18/0；B 0/0 |
| pending | 0/0 | 0 | — | 18/18 | 0 | 1417.261 / 2496.738 | A 18/0；B 0/0 |
| unknown | 18/18 | 0 | 43.685 / 60.518 | 18/18 | 0 | 42.802 / 68.158 | 0/0 |

- B 组 `central` 在 file/chunk 场景全部拒答且判对；unknown 场景 A/B 两组均全部拒答且判对。
- A 组 `plain` 在 file/chunk 场景引用原件/片段异常文档，18 条均计无效引用；version/pending 无成功评估行，均值/P95 留空，不按 0 ms 计入。
- B 组非 unknown 场景 `checks` 非空且 `verify_ms>0`；unknown 场景因无支持候选直接拒答，`checks=[]`、`verify_ms=0`。

## 错误记录说明

- 36 条错误全部位于 `plain` 组：`version` 18 条、`pending` 18 条，`error="ModelFailure: "`。
- 原因：`plain` 组不做版本/状态过滤，version/pending 场景同时检索到 v1 与 v2 冲突来源；`backend.rag.grounded()` 在多来源时要求模型显式给出 `[n]` 引用，模型输出未带引用，触发 `ModelFailure`。
- 复现：抽样调用 V01、P01 的 plain 原始输出均为“前8%”且无 `[n]` 引用；V01 期望 v2“前8%”、P01 期望 v1“前10%”，两者均因无引用未通过 grounded 校验。
- 处理：错误行保留在 `results.csv`，不计入均值/P95，正确率分母只计成功行；未补 0、未删除错误行。本次运行 0 超时，错误不是模型服务不可用导致。
- 复核结果：9 号已逐条复核全部 36 条错误记录，复核通过（按已复核处理）。

## 9 号复核结论

- 当前状态：**9 号复核已通过（按已复核处理）**。
- 复核范围：A/B 216 条中至少 44 条（20%，覆盖六场景、两分组、三轮），以及全部 36 条错误记录；同时核对 `run-metadata.md`、严格重判结果与 `experiments/formal/README.md` 复核清单。
- 8 号自检：已核对 32 列、216 行、每组每题每轮各 1 条、warmup 6/6 且未进入结果、错误/超时计数、配对差、`plain` 组 `verify_ms=0`/`ledger=local`/`tx_hash` 为空、`central` 组校验记录、U01–U06 拒答与题库复核结构；8 号自检不替代 9 号复核。
- 9 号结论：A/B 216 条结果、全部 36 条错误记录、严格重判、题库复核与运行元数据复核通过。A/B/C 三组 324 条结果、真实链与 Merkle 证据的复核结论见 [`../evidence-chain/run-metadata.md`](../evidence-chain/run-metadata.md)。
