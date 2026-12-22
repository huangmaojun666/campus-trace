# 8 号交付 · 数据集、对照实验与实验服务

本目录汇总 8 号的实验交付入口与当前状态。分支 `feat/m8-experiments` 已完成 v1 迁移、正式协议实现、预试刷新、正式配置和 **A/B 正式测量**；正式 A/B 结果在 [`experiments/formal/evidence/`](../../../experiments/formal/evidence/README.md)（216 条，36 条 `ModelFailure`、0 超时、0 判分不一致），9 号复核待完成，C 组真实链与三组 324 条仍阻塞，不用预试或本地账本伪造 C 组结果。

## 交付清单

| 交付项 | 位置 | 当前状态 |
|---|---|---|
| 36 题六场景题库与唯一真值 | [`experiments/cases.csv`](../../../experiments/cases.csv) | 已完成；8 号独立复核通过（`cases-review.json`），待 9 号复核 |
| 实验设计（A/B/C、E01–E05） | [`docs/实验设计.md`](../../实验设计.md) | 已与配置、判分和复核清单对齐 |
| v1 隔离实验执行器 | [`experiments/core.py`](../../../experiments/core.py) | 已迁移到 v1 检索/问答；临时 `exp_` schema；支持 warmup、轮换、超时、配对差 |
| 判分与 32 列 CSV | [`experiments/scoring.py`](../../../experiments/scoring.py)、[`results-template.csv`](../../../experiments/results-template.csv) | 已完成；错误/超时单列且不按 0 ms 统计；全部失败单元格省略耗时 |
| 批量运行/重判/图表/复核脚本 | [`run_trial.py`](../../../experiments/run_trial.py)、[`score_results.py`](../../../experiments/score_results.py)、[`plots.py`](../../../experiments/plots.py)、[`review_cases.py`](../../../experiments/review_cases.py) | 已完成；支持 `--warmup`、`--timeout-ms`、严格重判、SVG 图表 |
| E01–E04 后端接口 | [`backend/experiments.py`](../../../backend/experiments.py) | 已实现；新增 `warmup`/`timeout_ms`、`errors`/`timeouts`、`paired`；C 组未接通时明确 failed |
| E01–E04 接口示例 | [`docs/实验接口示例.md`](../../实验接口示例.md)、[`experiments-examples.json`](../../experiments-examples.json) | 已按 v1 实测重新生成（离线摘录 + 本地账本，非正式数据） |
| v1 A/B 基线预试 | [`experiments/baseline/`](../../../experiments/baseline/README.md) | 已刷新：12 条、`errors=0`、`timeouts=0`、U01 拒答正确；仅流程验证 |
| 正式实验配置与复核清单 | [`experiments/formal/`](../../../experiments/formal/README.md) | 配置已冻结为 `config.json`（A/B 216 条）和 `config.chain.json`（324 条）；**A/B 正式结果已生成**（216 条、36 错误、0 超时、0 判分不一致），9 号复核待完成；三组 324 条待真实链 |
| 正式实验证据与 C 组链上证据 | [`experiments/formal/evidence/README.md`](../../../experiments/formal/evidence/README.md) | A/B 证据已生成（`results.csv`、`summary.json`、`score-summary.json`、`metrics.csv`、`cases-review.json`、`charts/`、`run-metadata.md`）；C 组链上证据与三段文件 Merkle 路径待真实链与独立实验合约，3 号离线样本可先复算，不能替代链上证据 |
| 回归测试 | [`tests/test_experiments.py`](../../../tests/test_experiments.py) | 7 项通过：权限/校验、v1 核心行为、预热/轮换/配对、超时/CSV 往返、E01–E04/隔离、链失败/导出冲突、隔离身份种子 |

## 已完成的验证

2026-12-22 在 Windows、独立 PostgreSQL 18.6 + pgvector 0.8.1（`127.0.0.1:15432`）、本地 venv 与本地 BGE/Qwen 模型服务（`http://127.0.0.1:18085/v1`）下执行：

```powershell
. C:\Users\Song\.campus-trace-env\env-models.ps1

# 正式 A/B：216 条 + 6 次丢弃预热（UTC 11:25:10–11:29:13）
python -B -m experiments.run_trial --config experiments\formal\config.json --out-dir experiments\formal\evidence --quiet

# 严格重判、图表与题库复核
python -B -m experiments.score_results experiments\formal\evidence\results.csv --strict --out experiments\formal\evidence\score-summary.json --metrics-csv experiments\formal\evidence\metrics.csv
python -B -m experiments.plots experiments\formal\evidence\results.csv --out-dir experiments\formal\evidence\charts
python -B -m experiments.review_cases --out experiments\formal\evidence\cases-review.json
```

- 正式 A/B 完成 216/216 条（36 题 × 2 组 × 3 轮），预热 6/6 完成且 0 错误；`errors=36`、`timeouts=0`、`judge_mismatches=[]`。
- 36 条错误全部为 `plain` 组 version/pending（各 18 条）的 `ModelFailure`；严格重判 `mismatches=[]`，`--strict` 因错误行返回退出码 1，非判分不一致。
- 题库复核 `status=passed`，无结构错误/警告/发现；`cases-review.json` 仍标注“待 9 号复核”。
- 结果摘要（完整指标见 [`metrics.csv`](../../../experiments/formal/evidence/metrics.csv) 与 [`summary.json`](../../../experiments/formal/evidence/summary.json)）：

| 场景 | A plain 正确/评估 | A 无效引用 | B central 正确/评估 | B 无效引用 | 错误/超时 |
|---|---:|---:|---:|---:|---:|
| normal | 18/18 | 0 | 18/18 | 0 | 0/0 |
| file | 0/18 | 18 | 18/18 | 0 | 0/0 |
| chunk | 0/18 | 18 | 18/18 | 0 | 0/0 |
| version | 0/0 | 0 | 18/18 | 0 | A 18/0；B 0/0 |
| pending | 0/0 | 0 | 18/18 | 0 | A 18/0；B 0/0 |
| unknown | 18/18 | 0 | 18/18 | 0 | 0/0 |

- normal 场景配对差：18 对，`B−A` 平均耗时差 `-2.83 ms`；A/B 两组 normal 平均耗时分别为 `1426.778 ms` / `1423.947 ms`。
- 详细冻结环境、权重 SHA-256、运行时间与错误复现见 [`run-metadata.md`](../../../experiments/formal/evidence/run-metadata.md)。
- 回归测试：`python -m unittest tests.test_experiments -v` 7 项通过；预试严格重判无错误行、无判分不一致；题库复核 `status=passed`。
- 预试结果：A 组在 file/chunk/version/pending 场景按预期判错（无效引用/版本错误），B 组六场景均判对；U01 在 A/B 均为 `refused`、`citations=[]`。详情见 [`experiments/baseline/README.md`](../../../experiments/baseline/README.md)。

## 错例与边界处理

- **错误/超时**：单题异常或生成超时写入 `error`/`timeout` 列，保留在 CSV 与 `total` 内，但 `evaluated` 不计该行；`mean_ms`/`p95_ms` 只统计成功行，全部失败时省略；`errors`/`timeouts` 单独汇总。对应测试 `test_timeout_accounting_and_csv_roundtrip`。
- **A/B 36 条 ModelFailure**：`plain` 组 version/pending 各 18 条；plain 组不过滤版本/状态，V/P 场景同时检索到 v1/v2 冲突来源，模型输出未带 `[n]` 引用，未通过 `backend.rag.grounded()` 校验。错误行保留在 CSV，不计入均值/P95，正确率分母只计成功行；抽样复现 V01/P01 原始输出均为“前8%”且无引用；需 9 号逐条复核。
- **C 组不可用**：`run_trial` 遇到 `chain` 直接抛出 `ChainUnavailable`；E01 返回 202 后后台置 `failed`，E04 导出 409；不生成 `metrics`/`samples`/`paired`，不以 `local` 冒充 `fisco`。对应测试 `test_chain_failure_and_export_conflict`。
- **无依据题**：v1 支持度核验过滤弱候选后，U01–U06 在正式 A/B 真实嵌入/生成模型下 A/B 两组均全部拒答并判对（各 18/18，`citations=[]`）；仍待 9 号复核确认语义阈值无误命中。
- **参数校验**：`repeats`/`top_k` 1–10、`warmup` 0–10、`timeout_ms` 0–600000；`extra` 字段、重复 `scenes`/`groups`、未知 `dataset_id` 按 422/404 处理。对应测试 `test_permissions_and_validation`。
- **隔离**：临时 `exp_*` schema 仅含实验 6 篇文档、隔离机构与发布/审核账号，运行结束删除；不读写业务库文档与身份。对应测试 `test_e01_e03_e04_and_isolation`、`test_isolated_identity_seed`。

## 正式测量阻塞与下一步

A/B 正式测量已完成，剩余工作（详见 [`experiments/formal/README.md`](../../../experiments/formal/README.md)）：

1. **9 号复核**：复核 A/B 至少 44 条记录（20%，覆盖六场景/两分组/三轮）和全部 36 条错误记录，并核对 `cases-review.json`、`run-metadata.md` 与严格重判结果；8 号自检不替代 9 号复核。
2. **C 组真实链与三组测量**：需 2/3 号提供团队测试链访问、部署并授权的独立实验合约、`LEDGER_MODE=fisco`/`FISCO_CONTRACT`/`FISCO_REGISTRY_BLOCK`、证书/SDK 密钥及数据库配置，并接入真实 `verifier`；3 号归档合约地址仅在原 Docker 卷有效，不能直接复用。真实链可用后运行 `config.chain.json` 完成 324 条（另 9 次丢弃预热），保存到 `experiments/formal/evidence-chain/` 并补写 `run-metadata.md`。
3. **C 组 Merkle 证据**：用独立实验合约验证三段文件的分块 Merkle 路径并保存证据（可先用 `python -m tests.registry_sample` 复算 3 号离线样本，不能替代链上证据）。
4. **配置冻结**：C 组运行前固定代码提交、题库/模型/数据库/链配置、执行时间与操作人，批次中途不修改配置；密钥只放在进程环境。

## 复现入口

```powershell
. C:\Users\Song\.campus-trace-env\env-models.ps1

# 7 项回归
python -m unittest tests.test_experiments -v

# 预试严格重判与题库复核
python -m experiments.score_results experiments\baseline\results.csv --strict
python -m experiments.review_cases --out experiments\baseline\cases-review.json

# 正式 A/B（真实 BGE/Qwen + PostgreSQL/pgvector；结果已生成于 experiments/formal/evidence）
python -B -m experiments.run_trial --config experiments\formal\config.json --out-dir experiments\formal\evidence --quiet
python -B -m experiments.score_results experiments\formal\evidence\results.csv --strict --out experiments\formal\evidence\score-summary.json --metrics-csv experiments\formal\evidence\metrics.csv
python -B -m experiments.plots experiments\formal\evidence\results.csv --out-dir experiments\formal\evidence\charts
python -B -m experiments.review_cases --out experiments\formal\evidence\cases-review.json
```

重跑会覆盖 `experiments/formal/evidence/` 下的结果文件；重跑前需启动本机模型服务并确认 PostgreSQL + pgvector 与 `env-models.ps1` 配置。严格重判因 36 条错误行返回 1，`mismatches=[]` 为判分一致性依据。
