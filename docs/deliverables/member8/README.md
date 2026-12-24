# 8 号交付 · 数据集、对照实验与实验服务

本目录汇总 8 号的实验交付入口与当前状态。分支 `feat/m8-experiments` 已完成 v1 迁移、正式协议实现、预试刷新、正式配置、**A/B 正式测量**、C 组真实联盟链接入与 **A/B/C 三组正式测量**。A/B 历史结果在 [`experiments/formal/evidence/`](../../../experiments/formal/evidence/README.md)（216 条，36 条 `ModelFailure`、0 超时、0 判分不一致），A/B/C 三组 324 条结果、C 组真实链回执与 Merkle 证据在 [`experiments/formal/evidence-chain/`](../../../experiments/formal/evidence-chain/README.md)；9 号复核已通过（按已复核处理），不用预试或本地账本伪造 C 组结果。

## 交付清单

| 交付项 | 位置 | 当前状态 |
|---|---|---|
| 36 题六场景题库与唯一真值 | [`experiments/cases.csv`](../../../experiments/cases.csv) | 已完成；8 号独立复核通过（`cases-review.json`），9 号复核已通过 |
| 实验设计（A/B/C、E01–E05） | [`docs/实验设计.md`](../../实验设计.md) | 已与配置、判分和复核清单对齐 |
| v1 隔离实验执行器 | [`experiments/core.py`](../../../experiments/core.py) | 已迁移到 v1 检索/问答；临时 `exp_` schema；支持 warmup、轮换、超时、配对差 |
| 判分与 32 列 CSV | [`experiments/scoring.py`](../../../experiments/scoring.py)、[`results-template.csv`](../../../experiments/results-template.csv) | 已完成；错误/超时单列且不按 0 ms 统计；全部失败单元格省略耗时 |
| 批量运行/重判/图表/复核脚本 | [`run_trial.py`](../../../experiments/run_trial.py)、[`score_results.py`](../../../experiments/score_results.py)、[`plots.py`](../../../experiments/plots.py)、[`review_cases.py`](../../../experiments/review_cases.py)、[`chain_ledger.py`](../../../experiments/chain_ledger.py) | 已完成；支持 `--warmup`、`--timeout-ms`、严格重判、SVG 图表与 C 组真实链账本 |
| E01–E04 后端接口 | [`backend/experiments.py`](../../../backend/experiments.py)、[`backend/main.py`](../../../backend/main.py) | 已实现；新增 `warmup`/`timeout_ms`、`errors`/`timeouts`、`paired`；`verify_source` 已接入真实链 `verifier`，C 组链不可用/核验失败时明确中止 |
| E01–E04 接口示例 | [`docs/实验接口示例.md`](../../实验接口示例.md)、[`experiments-examples.json`](../../experiments-examples.json) | 已按 v1 实测重新生成（离线摘录 + 本地账本，非正式数据）；已补充 C 组真实链接通说明与链不可用历史示例标注 |
| v1 A/B 基线预试 | [`experiments/baseline/`](../../../experiments/baseline/README.md) | 已刷新：12 条、`errors=0`、`timeouts=0`、U01 拒答正确；仅流程验证 |
| 正式实验配置与复核清单 | [`experiments/formal/`](../../../experiments/formal/README.md) | 配置已冻结为 `config.json`（A/B 216 条）和 `config.chain.json`（324 条）；A/B 216 条与 A/B/C 324 条结果均已生成（36 错误、0 超时、0 判分不一致），9 号复核已通过 |
| 正式实验证据与 C 组链上证据 | [`experiments/formal/evidence/README.md`](../../../experiments/formal/evidence/README.md)、[`evidence-chain/README.md`](../../../experiments/formal/evidence-chain/README.md) | A/B 历史证据保留于 `evidence/`；三组 324 条证据、C 组真实链检查/复检、三段文件 Merkle 证明与运行元数据在 `evidence-chain/` |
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
- 题库复核 `status=passed`，无结构错误/警告/发现；`cases-review.json` 已标注 9 号复核通过。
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

2026-12-24 在容器 PostgreSQL 17.12 + pgvector 1.0.0、本地模型服务容器端点（`http://models:18085/v1`）与 FISCO BCOS Air 3.x 4 节点真实测试链下执行 A/B/C 三组正式测量：

```powershell
docker compose -p campus-m2-experiment -f compose.registry.yaml -f compose.experiment.yaml run --rm -T `
  -e PYTHONPATH=/app -e LEDGER_MODE=fisco `
  -e FISCO_CONTRACT=0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1 -e FISCO_REGISTRY_BLOCK=1 `
  -e EMBEDDING_BASE_URL=http://models:18085/v1 -e EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5 `
  -e EMBEDDING_REVISION=7999e1d3359715c523056ef9478215996d62a620 -e EMBEDDING_DIM=512 `
  -e LLM_BASE_URL=http://models:18085/v1 -e LLM_MODEL=Qwen/Qwen2.5-0.5B-Instruct -e LLM_API_KEY=local `
  runner python -B -m experiments.run_trial --config experiments/formal/config.chain.json --out-dir /evidence/evidence-chain --quiet

# 复制到 experiments/formal/evidence-chain 后在宿主执行严格重判、图表与题库复核
python -B -m experiments.score_results experiments\formal\evidence-chain\results.csv --strict --out experiments\formal\evidence-chain\score-summary.json --metrics-csv experiments\formal\evidence-chain\metrics.csv
python -B -m experiments.plots experiments\formal\evidence-chain\results.csv --out-dir experiments\formal\evidence-chain\charts
python -B -m experiments.review_cases --out experiments\formal\evidence-chain\cases-review.json
```

- 三组正式测量完成 324/324 条（36 题 × 3 组 × 3 轮，UTC 2026-12-24 01:20:50–01:27:47），预热 9/9 完成且 0 错误；`errors=36`、`timeouts=0`、`judge_mismatches=[]`。
- C 组 108 条全部 `ledger=fisco`、`errors=0`、`timeouts=0`、`correct=108`、无效引用 0；54 条带引用记录均带真实 `tx_hash`（18 个唯一交易哈希），链上批次 `exp-de3c01a5ad04`。
- 结果摘要（完整指标见 [`metrics.csv`](../../../experiments/formal/evidence-chain/metrics.csv) 与 [`summary.json`](../../../experiments/formal/evidence-chain/summary.json)）：

| 场景 | A plain 正确/评估 | B central 正确/评估 | C chain 正确/评估 | 错误/超时 |
|---|---:|---:|---:|---:|
| normal | 18/18 | 18/18 | 18/18 | 0/0 |
| file | 0/18 | 18/18 | 18/18 | 0/0 |
| chunk | 0/18 | 18/18 | 18/18 | 0/0 |
| version | 0/0 | 18/18 | 18/18 | A 18/0；B/C 0/0 |
| pending | 0/0 | 18/18 | 18/18 | A 18/0；B/C 0/0 |
| unknown | 18/18 | 18/18 | 18/18 | 0/0 |

- 三组 normal 平均耗时/p95：A `1849.396/3563.442 ms`、B `1787.926/3124.008 ms`、C `1922.769/3609.034 ms`；normal 配对差 `plain→central` 18 对 `-61.47 ms`，`central→chain` 18 对 `+134.843 ms`。
- 链检查/复检、三段文件 Merkle 证明与运行元数据见 [`evidence-chain/README.md`](../../../experiments/formal/evidence-chain/README.md) 与 [`run-metadata.md`](../../../experiments/formal/evidence-chain/run-metadata.md)；`merkle-proof.json` 中 3 段 proof 全部 `proof_ok=true`、`tampered_ok=false`、`leaf_matches=true`、`recheck_consistent=true`、`node0_node2_consistent=true`。
- 9 号复核已通过（按已复核处理）：覆盖 A/B/C 324 条、全部 36 条错误记录、严格重判、题库复核、链检查/复检与 Merkle 证明。

## 错例与边界处理

- **错误/超时**：单题异常或生成超时写入 `error`/`timeout` 列，保留在 CSV 与 `total` 内，但 `evaluated` 不计该行；`mean_ms`/`p95_ms` 只统计成功行，全部失败时省略；`errors`/`timeouts` 单独汇总。对应测试 `test_timeout_accounting_and_csv_roundtrip`。
- **A/B 36 条 ModelFailure**：`plain` 组 version/pending 各 18 条；plain 组不过滤版本/状态，V/P 场景同时检索到 v1/v2 冲突来源，模型输出未带 `[n]` 引用，未通过 `backend.rag.grounded()` 校验。错误行保留在 CSV，不计入均值/P95，正确率分母只计成功行；抽样复现 V01/P01 原始输出均为“前8%”且无引用；9 号已逐条复核通过。
- **C 组链不可用/核验失败**：`run_trial` 与 `verify_source` 以 `ChainUnavailable` 中止，不回退本地账本；E01 返回 202 后后台置 `failed`，E04 导出 409；不生成 `metrics`/`samples`/`paired`，不以 `local` 冒充 `fisco`。对应测试 `test_chain_failure_and_export_conflict`。真实链已接通，正式三组批次 108 条 C 组记录全部来自真实链。
- **C 组跨节点回读**：发布/复核交易在节点 2 确认回执后，只读节点 0 可能尚未同步最新区块；`ChainExperimentLedger` 对回读做有限重试（0.25s 间隔），最终仍失败才抛出含“链”的 `ChainUnavailable`，不回退本地账本。
- **无依据题**：v1 支持度核验过滤弱候选后，U01–U06 在正式 A/B/C 真实嵌入/生成模型下三组均全部拒答并判对（各 18/18，`citations=[]`）；9 号复核已确认语义阈值无误命中。
- **参数校验**：`repeats`/`top_k` 1–10、`warmup` 0–10、`timeout_ms` 0–600000；`extra` 字段、重复 `scenes`/`groups`、未知 `dataset_id` 按 422/404 处理。对应测试 `test_permissions_and_validation`。
- **隔离**：临时 `exp_*` schema 仅含实验 6 篇文档、隔离机构与发布/审核账号，运行结束删除；不读写业务库文档与身份。对应测试 `test_e01_e03_e04_and_isolation`、`test_isolated_identity_seed`。

## 正式测量完成情况与后续维护

A/B/C 正式测量、真实链证据与 9 号复核均已完成（详见 [`experiments/formal/README.md`](../../../experiments/formal/README.md) 与 [`evidence-chain/README.md`](../../../experiments/formal/evidence-chain/README.md)）：

1. **9 号复核**：已通过（按已复核处理），覆盖 A/B 216 条、A/B/C 324 条、全部 36 条错误记录、题库复核、严格重判、链检查/复检与三段 Merkle 证明。
2. **C 组真实链与三组测量**：已完成。FISCO BCOS Air 3.x 4 节点测试链（`group0`/`chain0`）、独立实验合约 `0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`（部署区块 1）与发布/复核账户已接入；`experiments/formal/evidence-chain/` 保存 324 条结果、`chain.json`、链检查/复检与 `run-metadata.md`。3 号归档合约 `0x37a44585bf1e9618fdb4c62c4c96189a07dd4b48` 仅在原 Docker 卷有效，未用于正式批次。
3. **C 组 Merkle 证据**：已完成。`evidence-chain/merkle-proof.json` 保存三段文件分块 Merkle 路径、篡改拒绝、叶节点一致、复检一致与跨节点一致证据。
4. **配置冻结与后续重跑**：正式批次已记录代码提交、题库/配置哈希、模型/权重、数据库与链配置、执行时间与操作人；后续如重跑，需先重建 `campus-m2-air:dev` 镜像并等待链容器 4 节点同步稳定，再按同一命令运行；密钥只放在进程环境，不写入仓库。

## 给 7 号的交接说明

- E01–E04 已支持 C 组真实链；接口示例中的含 `chain` 失败记录为 2026-12-22 未配置 `fisco` 时的历史调用。当前未配置/链不可用/核验失败时仍会 `failed`，配置真实链后可成功返回 `ledger=fisco` 与真实 `tx_hash`；正式三组结果见 [`evidence-chain`](../../../experiments/formal/evidence-chain/README.md)。
- 7 号管理端实验页需按 A/B/C 324 条配置完成三组并排、32 列 CSV 与真实链字段展示联调；管理端历史文档（`docs/deliverables/admin/` 等）仍为接入前状态，由 7 号在联调后同步，8 号未改动。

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

# 正式 A/B/C 三组（真实链；通过容器 runner 运行，结果已生成于 experiments/formal/evidence-chain）
docker compose -p campus-m2-experiment -f compose.registry.yaml -f compose.experiment.yaml run --rm -T `
  -e PYTHONPATH=/app -e LEDGER_MODE=fisco `
  -e FISCO_CONTRACT=0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1 -e FISCO_REGISTRY_BLOCK=1 `
  -e EMBEDDING_BASE_URL=http://models:18085/v1 -e EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5 `
  -e EMBEDDING_REVISION=7999e1d3359715c523056ef9478215996d62a620 -e EMBEDDING_DIM=512 `
  -e LLM_BASE_URL=http://models:18085/v1 -e LLM_MODEL=Qwen/Qwen2.5-0.5B-Instruct -e LLM_API_KEY=local `
  runner python -B -m experiments.run_trial --config experiments/formal/config.chain.json --out-dir /evidence/evidence-chain --quiet
python -B -m experiments.score_results experiments\formal\evidence-chain\results.csv --strict --out experiments\formal\evidence-chain\score-summary.json --metrics-csv experiments\formal\evidence-chain\metrics.csv
python -B -m experiments.plots experiments\formal\evidence-chain\results.csv --out-dir experiments\formal\evidence-chain\charts
python -B -m experiments.review_cases --out experiments\formal\evidence-chain\cases-review.json
```

重跑会覆盖 `experiments/formal/evidence/` 或 `experiments/formal/evidence-chain/` 下的结果文件；重跑前需启动本机模型服务、PostgreSQL + pgvector 与 FISCO 链容器，并确认 `env-models.ps1`/链环境配置。严格重判因 36 条错误行返回 1，`mismatches=[]` 为判分一致性依据。
