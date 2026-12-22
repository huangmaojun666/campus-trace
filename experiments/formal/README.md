# 8 号正式实验配置与复核清单

本目录保存正式测量配置、运行前置条件和 9 号复核交接要求。**A/B 正式结果已生成**（216 条，36 条错误、0 超时、0 判分不一致，9 号复核待完成），见 [`evidence/README.md`](evidence/README.md)；C 组真实链与三组 324 条结果仍待完成。已有预试只作流程验证，见 [`../baseline/README.md`](../baseline/README.md)。

## 配置

| 文件 | 分组 | 正式记录 | 预热（不计入） | 用途 |
|---|---|---:|---:|---|
| [`config.json`](config.json) | A `plain`、B `central` | `36 × 2 × 3 = 216` | `3 × 2 = 6` | 真实链未接通时的 A/B 正式测量 |
| [`config.chain.json`](config.chain.json) | A `plain`、B `central`、C `chain` | `36 × 3 × 3 = 324` | `3 × 3 = 9` | 真实链、verifier 与独立实验合约就绪后的三组正式测量 |

共同参数：`dataset_id=campus-v1`、六类场景全量、`repeats=3`、`top_k=3`、`seed=42`、`warmup=3`、`timeout_ms=30000`。

## 当前前置条件与阻塞

截至正式 A/B 批次（2026-12-22 UTC），条件状态如下：

1. **v1 实验执行器与题库**：已完成 `experiments/core.py` 向 v1 检索/问答迁移，包含 `mode/encoder/checks/candidates/timeout` 字段、32 列 CSV、预热、轮换、超时/错误单列与配对差；`experiments.review_cases` 已按 v1 支持度阈值复核通过（待 9 号复核）。
2. **PostgreSQL pgvector**：本机已完成配置：PostgreSQL 18.6（`127.0.0.1:15432`）已安装并启用 pgvector 0.8.1，临时 `exp_` schema 可使用 `vector` 类型；正式 A/B 使用真实向量检索。
3. **本机模型服务**：本机已完成配置：本地 BGE/Qwen 权重与模型服务 `http://127.0.0.1:18085/v1` 可用，正式 A/B 使用 `BAAI/bge-small-zh-v1.5`（revision `7999e1d3359715c523056ef9478215996d62a620`，dim 512）与 `Qwen/Qwen2.5-0.5B-Instruct`；模型/权重哈希与运行时间见 [`evidence/run-metadata.md`](evidence/run-metadata.md)。仓库外 `env-models.ps1` 已加载以下变量（`LLM_API_KEY=local` 仅用于本机无鉴权服务；正式运行不得留空退回 `offline-extractive`）：
   - `EMBEDDING_BASE_URL=http://127.0.0.1:18085/v1`
   - `EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5`
   - `EMBEDDING_REVISION=7999e1d3359715c523056ef9478215996d62a620`
   - `EMBEDDING_DIM=512`
   - `LLM_BASE_URL=http://127.0.0.1:18085/v1`
   - `LLM_MODEL=Qwen/Qwen2.5-0.5B-Instruct`
   - `LLM_API_KEY=local`
4. **C 组真实链**：仍阻塞。C 组当前在 `run_trial` 中会以 `ChainUnavailable` 失败，不会回退本地账本。正式三组测量还需 2/3 号提供可用的团队测试链授权、部署并授权的独立实验合约、`LEDGER_MODE=fisco` 与 `FISCO_CONTRACT`/`FISCO_REGISTRY_BLOCK`、证书/SDK 密钥和数据库配置，并在 `backend/main.py` 接入真实 `verifier`。3 号归档的独立实验合约 `0x37a44585bf1e9618fdb4c62c4c96189a07dd4b48` 仅在原 Docker 卷有效，不能直接当作团队链地址使用。真实链可用后还需用独立实验合约验证三段文件的分块 Merkle 路径并保存证据（离线样本可用 `python -m tests.registry_sample` 复算，不能替代链上证据）。
5. **配置冻结**：A/B 批次已按 [`evidence/run-metadata.md`](evidence/run-metadata.md) 冻结并记录代码提交、题库校验和、模型权重/修订、PostgreSQL/pgvector 版本、执行时间（UTC）与操作人；C 组三组运行前同样冻结链群组/合约/区块等配置，正式批次中途不修改检索、生成、判分或配置。密钥只放在进程环境，不写入仓库。
6. **9 号复核**：A/B 正式结果已生成，9 号需复核至少 20% 的 A/B 记录（216 条至少 44 条）以及全部 36 条错误记录；三组 324 条生成后还需至少 65 条及全部错误/超时记录。8 号自检不能替代 9 号复核。

## 测量协议

- **预热**：每组先执行 `warmup=3` 轮（使用已选题中的第一道 normal 题），结果全部丢弃，不计入 `results.csv`、均值、P95 或正确率；`summary.json` 单独记录 `warmup.completed` 与 `warmup.errors`。
- **执行顺序**：每个案例先重置隔离数据集再评测；同一案例按轮次轮换分组，`shift=(seed+repeat-1) % len(groups)`。`seed=42` 时，A/B 三组轮换为：第 1 轮 `plain,central`，第 2 轮 `central,plain`，第 3 轮 `plain,central`；A/B/C 为：第 1 轮 `plain,central,chain`，第 2 轮 `central,chain,plain`，第 3 轮 `chain,plain,central`。
- **计时边界**：`latency_ms` 覆盖单题检索、校验与生成全过程；数据集重建和向量同步在计时外完成。`verify_ms` 仅 B/C 组记录校验耗时，A 组为 0。`timeout_ms=30000` 仅限制生成阶段，超时记 `timeout=true`、`error=TimeoutError: 生成超时`。
- **失败处理**：错误与超时行保留在 CSV，但**不按 0 ms 计入**均值/P95，正确率分母只计成功行；`summary.json` 与指标行分别记录 `errors`、`timeouts`。全部失败时 `mean_ms`/`p95_ms` 为空。
- **指标**：回答正确率（答案、引用版本与无冲突引用同时正确）、无效引用率（无引用记 `—`）、正常题平均耗时与 P95（每组 18 条有效记录取排序后第 18 个值）；按同一题同一轮配对计算 `B−A`、`C−B` 平均耗时差（`summary.json` 的 `paired`，仅 normal 场景）。
- **隔离要求**：实验只在临时 `exp_` schema 中读写 6 篇实验文档和隔离身份，不读写业务库文档；每次运行结束删除临时 schema。业务 API 的 `chain` 请求和实验 C 组都不得用 `local` 冒充 `fisco`。

## 运行步骤

加载仓库外环境并确认模型/数据库配置后，在仓库根目录执行：

```powershell
. C:\Users\Song\.campus-trace-env\env-models.ps1

# 正式 A/B：216 条（另加 6 次丢弃预热）
python -B -m experiments.run_trial --config experiments\formal\config.json --out-dir experiments\formal\evidence --quiet

# 严格重新判分（本次因 36 条错误行返回 1，mismatches=[]；有错误行或判分不一致时返回非零）
python -B -m experiments.score_results experiments\formal\evidence\results.csv --strict --out experiments\formal\evidence\score-summary.json --metrics-csv experiments\formal\evidence\metrics.csv

# 重新生成图表与题库复核
python -B -m experiments.plots experiments\formal\evidence\results.csv --out-dir experiments\formal\evidence\charts
python -B -m experiments.review_cases --out experiments\formal\evidence\cases-review.json

# 真实链就绪后运行三组：324 条（另加 9 次丢弃预热）
python -B -m experiments.run_trial --config experiments\formal\config.chain.json --out-dir experiments\formal\evidence-chain --quiet
```

A/B 批次已在 [`evidence/run-metadata.md`](evidence/run-metadata.md) 记录：`git rev-parse HEAD`、配置文件名、`cases.csv` SHA-256、模型名称/修订/权重 SHA-256、PostgreSQL 与 pgvector 版本、模型服务地址（不含密钥）、`LEDGER_MODE`/链群组/合约/区块（C 组）、开始与结束 UTC 时间、操作人、`errors/timeouts` 汇总及 9 号复核结论。三组运行后在 `evidence-chain/run-metadata.md` 记录同样字段。

## 交接给 9 号的复核清单

- [ ] 核对 `results.csv` 为 32 列，`rows` 与 `total` 一致（A/B 216；三组 324），`repeat` 覆盖 1–3 且每题为每组每轮各 1 条。
- [ ] 核对 `summary.json` 的 `warmup.completed` 等于 `warmup × groups`，预热记录未进入 `results.csv`。
- [ ] 抽查至少 20% 记录（A/B ≥44 条，三组 ≥65 条），覆盖六类场景、各分组与各轮次；复核 `answer`、`citations`、`mode`、`refused`、`correct` 与题库真值一致。
- [ ] 复核**全部** `error` 非空或 `timeout=true` 的行；确认它们未计入均值/P95，且 `errors`/`timeouts` 计数一致。
- [ ] 核对 `plain` 组 `verify_ms=0`、`ledger=local`、`tx_hash` 为空；`central` 组非 unknown 场景校验耗时和 `checks` 有记录（unknown 场景因无支持候选直接拒答，`checks=[]`、`verify_ms=0`）；`chain` 组 `ledger=fisco` 且 `tx_hash` 来自真实回执（不得与 local 混用）。
- [ ] 核对 `paired` 的 `pairs` 数量（A/B 每组 normal 应各 18 对；三组同理）与 `B−A`/`C−B` 差值。
- [ ] 确认 `cases-review.json` 无结构错误；确认 U01–U06 在真实嵌入与生成模型下无误命中。
- [ ] 核对三段文件 Merkle 路径证据：3 段各自证明复算得到登记根，篡改片段后证明失败；证据来自独立实验合约/测试环境，不混入演示数据。
- [ ] 核对 `run-metadata.md` 记录完整，配置在正式批次中未变更，C 组结果只来自真实链。
