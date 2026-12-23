# C 组真实链交接 · 2 号

2026-12-23，基于 `main@6287d0e` 和本次新增脚本。单机 Docker Desktop、FISCO BCOS Air 3.17.0、C SDK 3.7.0、PostgreSQL 17、pgvector。实验使用独立项目 `campus-m2-experiment` 的两个卷，与 WSL 演示链、3 号验收卷及业务库隔离。没有向局域网发布端口。

## 已验证的范围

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

链查询、故障演练和实验模块共 25 项测试通过。检索验证使用固定三段样例，无模型调用。加载本机真实配置后，当前 [run_trial](../../../../experiments/core.py) 仍在测量前抛出 ChainUnavailable。本目录无正式 A/B/C 样本。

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

## 3 号配合项

1. 复核上述部署交易和两组授权。沿用此卷时不必重新部署。新环境执行 prepare 后用新部署交易确认链身份。
2. 与 8 号确定正式六份文档的上链方案。实验卷账户是 `experiment-publisher.key`、`experiment-reviewer.key`，现有 [sync.py](../../../../chain/registry/sync.py) 固定使用 registry 前缀。正式签名应明确选择实验账户并核对授权。登记、待审、通过和换版都要回读事件，提供真实的审批交易与生效记录。
3. 不同场景会重用题库文档编号，清空临时数据库不会重置链上版本。按批次和场景隔离链上文档 ID 并保留到题库 ID 的映射，或使用独立合约分开互斥状态。文件、片段篡改场景仅改链下候选。

## 8 号配合项

1. 推荐在有 BGE、Qwen 的测量机复现独立卷。若沿用本机卷，须在本机 runner 内测量并提供可达的模型服务。当前 lab 网络为 internal，仅在容器内共享节点网络。正式运行前验证模型可达性，保持节点与数据库端口不对外开放。
2. runner 继承 [Compose](../../../../compose.registry.yaml) 的数据库、证书、SDK 和链参数。加载同卷刚生成的 `/evidence/chain.env`，其中只有 LEDGER_MODE、FISCO_CONTRACT、FISCO_REGISTRY_BLOCK。下列命令可核对正式配置选题数，不跑模型。

```powershell
docker compose -p campus-m2-experiment -f compose.registry.yaml -f compose.experiment.yaml run --rm -T runner python -c "import json; from experiments.core import trial_total; print(trial_total(json.load(open('experiments/formal/config.chain.json'))))"
```

3. 在实验入口接通真实链后才放行 chain。参考 [check_retrieval](../../../../chain/network/experiment.py)，绑定发布账户，将已回读的审批信息写入 docs、ledger_operations、version_events，再向 select 传入 backend.main.verify_source。链不可用时中止，保留 A/B 的原有核验方式。先验证六场景和引用哈希，再冻结代码、模型、题库和链配置。
4. 使用 [config.chain.json](../../../../experiments/formal/config.chain.json) 同批跑 36 题 × 3 组 × 3 轮，另丢弃 9 次预热。保存至 `experiments/formal/evidence-chain/`，补运行元数据、真实链证据、严格重判与图表。runner 的持久输出目录是 `/evidence`，对应宿主机 `runtime/c-lab`，容器退出前确保结果落在挂载目录中。保留现有 A/B 归档。
