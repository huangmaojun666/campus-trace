# C 组真实链交接 · 2 号

2026-12-23，基于 `main@6287d0e` 和本次新增脚本。单机 Docker Desktop、FISCO BCOS Air 3.17.0、C SDK 3.7.0、PostgreSQL 17、pgvector。实验使用独立项目 `campus-m2-experiment` 的两个卷，与 WSL 演示链、3 号验收卷及业务库隔离。没有向局域网发布端口。

**12 月 24 日更新**　[PR #26](https://github.com/huangmaojun666/campus-trace/pull/26) 的独立实验环境与 [PR #27](https://github.com/huangmaojun666/campus-trace/pull/27) 的真实链实验入口和正式结果均已合入 `main`。本页保留原始交接样例，文末说明当前网页的批次核验流程。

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

## 网页实验与独立链演练

上述五笔交易只用于链演练。当前完整版在同一节点网络内单独部署实验合约，使用独立实验发布员和审核员账户。网页先预检链连接与授权，启动后由[实验账本适配器](../../../../experiments/chain_ledger.py)登记并回读对应批次的数据。请从该批次的 summary.json 核对合约、链和批次编号，再到 results.csv 查看引用交易及校验原因。详见[实验接口](../../../实验接口示例.md)。
