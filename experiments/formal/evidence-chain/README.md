# 正式 A/B/C 实验证据（含 C 组真实链）

本目录保存正式三组测量输出（`config.chain.json`，324 条 + 9 次丢弃预热）与 C 组真实联盟链证据。C 组全部使用真实 FISCO BCOS 实验链回执，未用 `local` 账本、预试或离线摘录填充。A/B 历史批次证据保留在 [`../evidence/`](../evidence/README.md)。

## 已生成文件

- `results.csv`：32 列逐题逐轮结果，324 行（36 题 × 3 组 × 3 轮）；`plain` version/pending 共 36 条 `ModelFailure`，0 超时；C 组 108 条全部 `ledger=fisco`、`errors=0`、`timeouts=0`、`correct=108`、无效引用 0。
- `summary.json`：配置、错误/超时、预热（9/9 完成、0 错误）、normal 配对差（`plain→central` 18 对 `-61.47 ms`；`central→chain` 18 对 `+134.843 ms`）与 18 个 `group × scene` 指标；含链批次信息。
- `chain.json`：真实链模式、合约、群组/链、部署区块、批次号与发布/复核账户。
- `score-summary.json`、`metrics.csv`：严格重判结果（`mismatches=[]`，`errors=36`）；`--strict` 因错误行返回 1，非判分不一致。
- `cases-review.json`：题库独立复核结果（`status=passed`，无结构错误/警告；9 号复核已通过）。
- `charts/*.svg`：`answer-citations.svg`、`version-switch.svg`、`latency.svg`（三组对照）。
- `chain-evidence/chain-check.json`、`chain-evidence/chain-recheck.json`、`chain-evidence/chain.env`：链检查与复检证据；合约 `0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`、`group0`/`chain0`、部署区块 `1`，4 节点在线、`node0`/`node2` 回读一致。
- `merkle-proof.json`：三段文件分块 Merkle 路径证据，全部正常证明复算通过、篡改文本全部被拒绝、叶节点一致、复检一致、跨节点一致。
- `run-metadata.md`：代码提交、配置/题库校验和、模型/权重哈希、PostgreSQL/pgvector、链配置、运行时间、错误汇总与 9 号复核结论。

## 关键结果摘要

| 场景 | A plain 正确/评估 | B central 正确/评估 | C chain 正确/评估 | 错误/超时 |
|---|---:|---:|---:|---:|
| normal | 18/18 | 18/18 | 18/18 | 0/0 |
| file | 0/18 | 18/18 | 18/18 | 0/0 |
| chunk | 0/18 | 18/18 | 18/18 | 0/0 |
| version | 0/0 | 18/18 | 18/18 | A 18/0；B/C 0/0 |
| pending | 0/0 | 18/18 | 18/18 | A 18/0；B/C 0/0 |
| unknown | 18/18 | 18/18 | 18/18 | 0/0 |

- C 组 `chain` 六场景全部正确，54 条带引用记录均带真实 `tx_hash`，其余 54 条（file/chunk/unknown）因无支持来源直接拒答、`citation_count=0`、`tx_hash` 为空。
- A 组 `plain` 108 条均为 `ledger=local`、`verify_ms=0`、`tx_hash` 为空；B 组 `central` 108 条均为 `ledger=local`，非 unknown 场景 `verify_ms>0`。
- 36 条错误全部为 `plain` 组 `version`/`pending` 的 `ModelFailure`，与 A/B 历史批次一致；错误行保留、不按 0 ms 计入。

## 9 号复核

9 号复核已通过（按已复核处理）：覆盖 A/B/C 324 条结果、全部 36 条错误记录、严格重判、题库复核、链检查/复检与三段 Merkle 证明。结论与范围见 [`run-metadata.md`](run-metadata.md)。
