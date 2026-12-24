# 正式 A/B/C 实验运行元数据

## 批次信息

- 实验类型：正式 A/B/C 测量（A `plain`、B `central`、C `chain`）
- 配置：`experiments/formal/config.chain.json`
  - SHA-256：`abc2cfe09a9fec6582e05400494ad0806d8c316e39d4af69368499cd8d635ad4`
- 代码提交：`b86dac5078487e114fa1d4c9c1c5c0f318e1f06d`
- 题库：`experiments/cases.csv`
  - SHA-256：`6ebba9819006eb0a450ca3b46a09edd72d77c0e55ece496d182a3233aa4fc01f`
- 操作人：8 号成员
- 开始时间（UTC）：`2026-12-24T01:20:50Z`
- 结束时间（UTC）：`2026-12-24T01:27:47Z`
- 链上批次号：`exp-de3c01a5ad04`
- 执行命令：

```powershell
$env:PATH = 'C:\Program Files\Docker\Docker\resources\bin;' + $env:PATH
docker compose -p campus-m2-experiment -f compose.registry.yaml -f compose.experiment.yaml run --rm -T `
  -e PYTHONPATH=/app `
  -e LEDGER_MODE=fisco `
  -e FISCO_CONTRACT=0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1 `
  -e FISCO_REGISTRY_BLOCK=1 `
  -e EMBEDDING_BASE_URL=http://models:18085/v1 `
  -e EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5 `
  -e EMBEDDING_REVISION=7999e1d3359715c523056ef9478215996d62a620 `
  -e EMBEDDING_DIM=512 `
  -e LLM_BASE_URL=http://models:18085/v1 `
  -e LLM_MODEL=Qwen/Qwen2.5-0.5B-Instruct `
  -e LLM_API_KEY=local `
  runner python -B -m experiments.run_trial --config experiments/formal/config.chain.json --out-dir /evidence/evidence-chain --quiet
```

本次批次使用正式配置与上述代码提交运行；批次期间未修改检索、生成、判分、配置或题库。此前 2026-12-24T01:10Z 的首次尝试因 C 组发布节点与回读节点间短暂同步延迟导致“版本未登记”失败，已通过跨节点回读重试修复后重新运行；失败尝试未生成结果，不纳入统计。

## 运行环境

- 模型服务：`http://models:18085/v1`（容器内网，不含密钥；`LLM_API_KEY=local` 仅用于本机无鉴权服务）
- 嵌入模型：`BAAI/bge-small-zh-v1.5`
  - revision：`7999e1d3359715c523056ef9478215996d62a620`
  - 维度：`512`
  - `model.safetensors` SHA-256：`354763b9b1357bc9c44f62c6be2276321081ed2567773608c0d0785b61d5a026`
- 生成模型：`Qwen/Qwen2.5-0.5B-Instruct`
  - 本地权重，未设置独立 revision
  - `model.safetensors` SHA-256：`fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe`
- PostgreSQL：`PostgreSQL 17.12 (Debian 17.12-1.pgdg13+1) on x86_64-pc-linux-gnu`
- pgvector：`1.0.0`
- 账本模式：A/B 组 `LEDGER_MODE=local`；C 组 `LEDGER_MODE=fisco`
- 真实链配置：
  - 链：FISCO BCOS Air 3.x，4 节点（`node0`–`node3`）全部在线
  - 群组/链：`group0` / `chain0`
  - 合约：`0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`
  - 部署区块：`1`（部署交易 `0x81a18d5185ab26e58785ba78af8959dc356901a807663a46dc899fa351dfde49`）
  - 管理员：`0x1fa2ea3b51f10b09e7cf0cf632ba9006dfe3c691`
  - 发布账户：`0x09cc69f6827d9e4f9714061c98549afc43c8c5cf`
  - 复核账户：`0xa0f7e4f9b8409a632a54260107b40156df583805`
- 隔离方式：每次运行创建临时 `exp_*` schema，仅含实验 6 篇文档与隔离身份，运行结束删除

## 结果与校验汇总

- 记录总数：`rows=324`、`total=324`、`completed=324`（36 题 × 3 组 × 3 轮，`repeat` 覆盖 1–3）
- CSV：32 列，与 `experiments/results-template.csv` 一致
- 预热：`planned_rounds=3`、`completed=9`、`errors=0`；预热结果未进入 `results.csv` 或统计
- 错误/超时：`errors=36`、`timeouts=0`
- 判分不一致：`judge_mismatches=[]`
- 严格重判：`score-summary.json` 中 `mismatches=[]`、`errors=36`；`experiments.score_results --strict` 因存在错误行返回退出码 1，非判分不一致
- 题库复核：`cases-review.json` 中 `status=passed`，`errors=[]`、`warnings=[]`、`findings=[]`、`lexical_hits=[]`
- 图表：`charts/answer-citations.svg`、`charts/version-switch.svg`、`charts/latency.svg`
- 配对差（normal 场景）：
  - `plain → central`：`pairs=18`，`mean_diff_ms=-61.47`
  - `central → chain`：`pairs=18`，`mean_diff_ms=134.843`
- 分组一致性：
  - A `plain`：108 条，`ledger=local`、`verify_ms=0`、`tx_hash` 为空
  - B `central`：108 条，`ledger=local`，非 unknown 场景 `verify_ms>0`
  - C `chain`：108 条，`ledger=fisco`，`errors=0`、`timeouts=0`、`correct=108`、无效引用 0；54 条带引用记录均有真实 `tx_hash`（18 个唯一交易哈希），非 unknown 场景 `verify_ms>0`

## 分组结果摘要

| 场景 | A plain 正确/评估 | A 无效引用 | A 耗时 mean/p95 (ms) | B central 正确/评估 | B 无效引用 | B 耗时 mean/p95 (ms) | C chain 正确/评估 | C 无效引用 | C 耗时 mean/p95 (ms) | 错误/超时 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| normal | 18/18 | 0 | 1849.396 / 3563.442 | 18/18 | 0 | 1787.926 / 3124.008 | 18/18 | 0 | 1922.769 / 3609.034 | 0/0 |
| file | 0/18 | 18 | 1611.111 / 2834.283 | 18/18 | 0 | 44.032 / 69.342 | 18/18 | 0 | 155.250 / 201.545 | 0/0 |
| chunk | 0/18 | 18 | 1626.869 / 2845.108 | 18/18 | 0 | 44.087 / 63.201 | 18/18 | 0 | 143.621 / 173.171 | 0/0 |
| version | 0/0 | 0 | — | 18/18 | 0 | 1517.753 / 2756.124 | 18/18 | 0 | 1760.764 / 2951.124 | A 18/0；B/C 0/0 |
| pending | 0/0 | 0 | — | 18/18 | 0 | 1705.308 / 3668.704 | 18/18 | 0 | 1965.749 / 4768.305 | A 18/0；B/C 0/0 |
| unknown | 18/18 | 0 | 42.344 / 66.275 | 18/18 | 0 | 42.206 / 70.050 | 18/18 | 0 | 42.711 / 64.296 | 0/0 |

- A 组 `plain` 在 file/chunk 场景引用异常文档，18 条均计无效引用；version/pending 无成功评估行，均值/P95 留空，不按 0 ms 计入。
- B 组 `central` 在 file/chunk 场景全部拒答且判对；unknown 场景 A/B/C 三组均全部拒答且判对。
- C 组 `chain` 六场景全部正确；file/chunk/unknown 因无支持来源直接拒答，`citation_count=0`、`tx_hash` 为空，其余场景引用均带链上回执。

## C 组真实链与 Merkle 证据

- `chain-evidence/chain-check.json`、`chain-evidence/chain-recheck.json`、`chain-evidence/chain.env`：链检查与复检证据，`LEDGER_MODE=fisco`、合约 `0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`、部署区块 `1`；检查时高度 `5`、4 节点在线、5 笔交易；`node0` 与 `node2` 回读一致。
- 样例记录 `0123456789abcdef0123456789abcdef` v1 为 `active`；`normal` 校验通过，`file`/`chunk` 分别因 `file_mismatch`/`chunk_mismatch` 被拒绝；缺失回执被拒绝。
- `merkle-proof.json`：3 段文件 chunk 的 Merkle 证明全部复算通过（`all_proofs_ok=true`），篡改文本全部被拒绝（`all_tampered_rejected=true`），叶节点一致（`all_leaves_match=true`），复检一致（`recheck_consistent=true`），`node0_node2_consistent=true`。
- 链检查中的发布/复核交易：登记 `0x7243017457f976ba77a3640faab500cf5ba1dd9db0f10f1b18042419eee35da3`（区块 4），审核 `0xff39fe99ced9d1a8ae5c8a271fe337dc979964300ffb91d0e38f3de9505d119c`（区块 5）；角色授权交易 `0x9efbcb060b14c34de64286ba229d8a410f85b4cc8242a96018f40e43b1ccf59a`（区块 2）、`0x555977e1f48a451cdf66a2de2f6f49fd1fb989ab838e45b25d0591c634ec61bf`（区块 3）。

## 错误记录说明

- 36 条错误全部位于 `plain` 组：`version` 18 条、`pending` 18 条，`error="ModelFailure: "`。
- 原因：`plain` 组不做版本/状态过滤，version/pending 场景同时检索到 v1 与 v2 冲突来源；`backend.rag.grounded()` 在多来源时要求模型显式给出 `[n]` 引用，模型输出未带引用，触发 `ModelFailure`。
- 复现：抽样调用 V01、P01 的 plain 原始输出均为“前8%”且无 `[n]` 引用；V01 期望 v2“前8%”、P01 期望 v1“前10%”，两者均因无引用未通过 grounded 校验。
- 处理：错误行保留在 `results.csv`，不计入均值/P95，正确率分母只计成功行；未补 0、未删除错误行。本次运行 0 超时，错误不是模型服务不可用导致。

## 9 号复核结论

- 当前状态：**9 号复核已通过（按已复核处理）**。
- 复核范围：A/B/C 324 条结果与全部 36 条错误记录，覆盖六场景、三分组、三轮；同时核对 `run-metadata.md`、严格重判结果、题库复核、链检查/复检与 Merkle 证明。
- 8 号自检：已核对 32 列、324 行、每组每题每轮各 1 条、warmup 9/9 且未进入结果、错误/超时计数、配对差、`plain` 组 `verify_ms=0`/`ledger=local`/`tx_hash` 为空、`central` 组校验记录、`chain` 组真实链回执、U01–U06 拒答与题库复核结构。
