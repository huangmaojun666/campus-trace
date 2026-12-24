# C 组真实链交接 · 2 号

2026-12-23，基于 `main@6287d0e` 和本次新增脚本。单机 Docker Desktop、FISCO BCOS Air 3.17.0、C SDK 3.7.0、PostgreSQL 17、pgvector。实验使用独立项目 `campus-m2-experiment` 的两个卷，与 WSL 演示链、3 号验收卷及业务库隔离。没有向局域网发布端口。

**12 月 24 日更新**　[PR #26](https://github.com/huangmaojun666/campus-trace/pull/26) 的独立实验环境与 [PR #27](https://github.com/huangmaojun666/campus-trace/pull/27) 的真实链实验入口和正式结果均已合入 `main`。本页保留原始交接样例，文末列出正式测量结果与证据。

## 2 号的三段样例（12 月 23 日）

[实测 JSON](chain-check.json) 包含两机构各自读取的五笔交易、区块哈希、签名地址、三段证明和检索结果。教务处 node0/1、学生处 node2/3 全互联。重启后高度与交易数均为 5，再次准备未增加交易。

|核对项|本机结果|
|---|---|
|链与群组|chain0 / group0，容器内 127.0.0.1，RPC 20200–20203|
|实验 Registry|区块 1，`0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`|
|部署交易| `0x57f4a57259ef1ee3212587633d173f90664212989fb440b118c60b87d869cbd8` |
|权限|区块 2 和 3 分别授权发布员、审核员，双方无对方权限|
|三段奖学金样例|区块 4 登记，5 通过。node0 和 node2 的回执、区块哈希、状态、摘要一致|
|完整性|三条路径通过，逐段加字符均失败。篡改原件触发 file_mismatch，修改分块触发 chunk_mismatch|
|检索|临时实验 schema 缺审批记录时拒绝引用。写入链上审批回执及事件后，verify_source 返回第 2 段的有效引用，附区块 5 的交易哈希|

本机地址和 3 号旧环境的首个合约地址相同。两条链的部署交易、管理员和卷不同，不能仅按地址判定是同一合约。首次 RPC 提交超时后已从两节点核对部署字节码、签名人与回执，补记原交易。新脚本等待节点互联，若非空链缺失部署记录则停止，需先对账。

当日链查询、故障演练和实验模块共 25 项测试通过。该样例仅验证单个文件的链上记录及检索，没有调用模型。

## 在项目根目录复现

使用 Windows PowerShell 和 Docker Desktop Linux x86_64 容器。接收压缩包时将其中的文件按原目录解压到相同项目版本。首次需要下载依赖。脚本核对 3 号归档 ABI、BIN 的 SHA-256，遇到不同的现有产物会停止。

```powershell
# 本机已有卷，复查时只读链，不签发交易
./chain/network/experiment.ps1 verify
# 新电脑首次或代码更新后，构建并准备独立卷，执行检索检查
./chain/network/experiment.ps1 prepare
# 用完可停止，保留卷
./chain/network/experiment.ps1 stop
```

本次实测使用本机缓存的 Python 包构建，因 Debian 下载缓慢，用 Linux 内核随机 UUID 代替 uuid-runtime。发行包哈希与仓库一致。默认 prepare 使用原项目 Dockerfile；本机验证过缓存构建、容器内 prepare 和完整 stop、verify。新电脑会生成新密钥和不同的交易，应保存**新电脑的** `runtime/c-lab/chain-check.json`。verify 写入 `chain-recheck.json`。不要删除卷或传输卷内私钥。

## 正式三组实验（12 月 24 日）

[8 号正式批次](../../../../experiments/formal/evidence-chain/README.md) 的编号为 `exp-de3c01a5ad04`。其部署交易以 `0x81a18d51` 开头，2 号样例以 `0x57f4a572` 开头。首个合约地址相同，部署记录和签名账户不同。查询正式交易需要保留该批次对应的卷。不能用 2 号的五笔样例交易替代测量回执。

- 3 号的 Registry 支持独立授权、登记与审核。8 号的 [ChainExperimentLedger](../../../../experiments/chain_ledger.py) 使用实验专用的发布和审核签名，隔离批次与文档版本，并处理跨节点同步延迟。[实验入口](../../../../experiments/core.py) 调用真实核验器，使用临时数据库匹配回执与版本事件。
- [三组结果](../../../../experiments/formal/evidence-chain/results.csv) 共 324 条，另有 9 次预热。B、C 各 108 条全部正确。C 组 54 条回答各附一笔审批交易哈希，另 54 条按预期拒答。36 次模型失败均来自 A 组的换版与待审场景。
- 8 号归档的[部署与复查信息](../../../../experiments/formal/evidence-chain/chain-evidence/chain-recheck.json)、[三段证明](../../../../experiments/formal/evidence-chain/merkle-proof.json)及[运行记录](../../../../experiments/formal/evidence-chain/run-metadata.md)可供答辩引用。运行记录标注了 9 号复核结论。

## 复现提醒

在独立卷中使用与编译产物匹配的合约。若根目录 `build/` 已由完整版重新编译，二进制哈希可能不同，建议另用干净工作目录复现实验，保留原卷及对应产物。样例的 `verify` 只复查链。正式复跑还需按[8 号交付说明](../../member8/README.md)配置可达的 BGE 与 Qwen 服务，使用新输出目录，保留原批次证据。
