# 8 号交付 · 数据集、对照实验与实验服务

本目录汇总 8 号的实验交付入口与当前状态。分支 `feat/m8-experiments` 已同步最新 `main`（`a5875cc`）并完成 v1 迁移、正式协议实现、预试刷新和正式配置；**正式测量尚未执行**，原因是 pgvector/模型、C 组真实链和 9 号复核条件未齐，不用预试或本地账本伪造正式结果。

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
| 正式实验配置与复核清单 | [`experiments/formal/`](../../../experiments/formal/README.md) | 配置已冻结为 `config.json`（A/B 216 条）和 `config.chain.json`（324 条）；正式结果待生成 |
| C 组链上证据与三段文件 Merkle 路径 | [`experiments/formal/evidence/README.md`](../../../experiments/formal/evidence/README.md) | 待真实链与独立实验合约；3 号离线样本可先复算，不能替代链上证据 |
| 回归测试 | [`tests/test_experiments.py`](../../../tests/test_experiments.py) | 7 项通过：权限/校验、v1 核心行为、预热/轮换/配对、超时/CSV 往返、E01–E04/隔离、链失败/导出冲突、隔离身份种子 |

## 已完成的验证

2026-12-22 在 Windows、独立 PostgreSQL 18.6（`127.0.0.1:15432`）、本地 venv 下执行：

```powershell
. C:\Users\Song\.campus-trace-env\env.ps1
python -m unittest tests.test_experiments -v
python -m experiments.score_results experiments\baseline\results.csv --strict
python -m experiments.review_cases --out experiments\baseline\cases-review.json
python -m experiments.run_trial --config experiments\formal\config.json --out-dir $env:TEMP\campus-trace-formal-check
```

- 测试 7/7 通过；预试严格重判无错误行、无判分不一致；题库复核 `status=passed`。
- 正式参数 A/B 演练（36 题 × 2 组 × 3 轮，`warmup=3`，`timeout_ms=30000`）在离线摘录/关键词/本地账本模式下可完整跑完 216 条正式记录 + 6 次丢弃预热，输出 12 个 `group × scene` 指标和 normal 场景 `B−A` 配对差；该演练**不是正式模型或真实链结果**，不得放入正式证据目录。
- 预试结果：A 组在 file/chunk/version/pending 场景按预期判错（无效引用/版本错误），B 组六场景均判对；U01 在 A/B 均为 `refused`、`citations=[]`。详情见 [`experiments/baseline/README.md`](../../../experiments/baseline/README.md)。

## 错例与边界处理

- **错误/超时**：单题异常或生成超时写入 `error`/`timeout` 列，保留在 CSV 与 `total` 内，但 `evaluated` 不计该行；`mean_ms`/`p95_ms` 只统计成功行，全部失败时省略；`errors`/`timeouts` 单独汇总。对应测试 `test_timeout_accounting_and_csv_roundtrip`。
- **C 组不可用**：`run_trial` 遇到 `chain` 直接抛出 `ChainUnavailable`；E01 返回 202 后后台置 `failed`，E04 导出 409；不生成 `metrics`/`samples`/`paired`，不以 `local` 冒充 `fisco`。对应测试 `test_chain_failure_and_export_conflict`。
- **无依据题**：v1 支持度核验过滤弱候选后，U01–U06 在离线预试中拒答；启用真实嵌入模型后仍须在正式测量中复核语义阈值，避免新的误命中。
- **参数校验**：`repeats`/`top_k` 1–10、`warmup` 0–10、`timeout_ms` 0–600000；`extra` 字段、重复 `scenes`/`groups`、未知 `dataset_id` 按 422/404 处理。对应测试 `test_permissions_and_validation`。
- **隔离**：临时 `exp_*` schema 仅含实验 6 篇文档、隔离机构与发布/审核账号，运行结束删除；不读写业务库文档与身份。对应测试 `test_e01_e03_e04_and_isolation`、`test_isolated_identity_seed`。

## 正式测量阻塞与下一步

正式运行前仍需完成（详见 [`experiments/formal/README.md`](../../../experiments/formal/README.md)）：

1. **pgvector**：当前本机 PostgreSQL 18.6 无 `vector` 扩展；需安装 pgvector 或使用带 pgvector 的 PostgreSQL 17 镜像。
2. **模型服务**：当前 venv 无 `torch`/`transformers`，无本地 BGE/Qwen 权重；需按 5 号说明启动 `scripts/local_models.py` 并配置 `EMBEDDING_*`、`LLM_*` 环境变量，确认使用真实模型而非 `offline-extractive`。
3. **C 组真实链与链上证据**：需 2/3 号提供团队测试链访问、部署并授权的独立实验合约、`LEDGER_MODE=fisco`/`FISCO_CONTRACT`/`FISCO_REGISTRY_BLOCK`、证书/SDK 密钥及数据库配置，并接入真实 `verifier`；3 号归档合约地址仅在原 Docker 卷有效，不能直接复用。真实链可用后还要用三段文件验证分块 Merkle 路径并保存证据（可先用 `python -m tests.registry_sample` 复算 3 号离线样本，不能替代独立实验合约证据）。
4. **冻结与运行**：固定代码提交、题库校验和、模型修订、数据库扩展版本、链配置与执行时间，按 `experiments/formal/README.md` 运行 A/B（216 条）或三组（324 条）并保存 `run-metadata.md`。
5. **9 号复核**：复核至少 20% 记录（A/B ≥44 条，三组 ≥65 条）和全部错误/超时记录；8 号自检不替代 9 号复核。

## 复现入口

```powershell
. C:\Users\Song\.campus-trace-env\env.ps1

# 7 项回归
python -m unittest tests.test_experiments -v

# 预试严格重判与题库复核
python -m experiments.score_results experiments\baseline\results.csv --strict
python -m experiments.review_cases --out experiments\baseline\cases-review.json

# 正式 A/B（依赖就绪后执行；当前缺少真实模型/pgvector，输出不能作为正式证据）
python -m experiments.run_trial --config experiments\formal\config.json --out-dir experiments\formal\evidence --quiet
```
