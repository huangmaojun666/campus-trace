# 4 号交接与四节点验收

本分支覆盖 K01–K05、D01–D08、旧库升级、身份与向量表迁移、交易队列和引用复核。运行时 [OpenAPI](../../openapi.json) 的 42 个 v1 方法与路径均可在[接口任务表](../../接口任务表.csv)定位。4 号负责其中 13 个。

## 合入顺序

基线为 `main@e41d0b9`。本分支包含 [#21](https://github.com/huangmaojun666/campus-trace/pull/21) 的 `68afdf4`，通过两个 merge commit 保留 3 号 `cead68b` 的 Registry 适配与 5 号 `1f65dd7` 的问答、解析和向量实现。组长可以先按普通 merge 合入 #21，再合入本分支。若直接合入本分支，#21 的代码也已包含。合入前请核对这两个成员分支是否有后续提交。此分支未引入其他管理端分支。

## 按需选择环境

|目的|入口|数据边界|
|---|---|---|
|开发与页面联调|根目录 `docker compose up -d --build --wait`，使用 [HTTP 示例](workflow.http)|local、关键词与离线摘录。学生端需要 v1 时设 `VITE_STUDENT_API=v1` 后重新构建|
|验证旧库与向量迁移|先看[备份、升级与核对 SQL](../../数据库.md)，再跑下方回归|旧 SQLite 只读导入。每个隔离测试使用独立 PostgreSQL schema，向量扩展在 public 共享|
|核验实际签名、回执和引用|独立 `compose.registry.yaml`，下方 PowerShell 命令|本机四节点内网、两个合约，临时业务 schema 结束时回收。不会提供常驻用户或页面|

### 本地回归

用测试项目运行，保留原始数据库备份。测试中使用独立样例账号，模型配置留空。

```sh
docker compose exec -T app python -m unittest discover -s tests -v
docker compose exec -T app python -m unittest tests.member4_verification -v
docker compose exec -T app python -m experiments.smoke
docker compose exec -T app python -m tests.export_api
```

迁移回归覆盖 SQLite 三个版本、原始摘要、跨机构冲突回滚、重复初始化后会话与向量保留。并发测试验证同一文档仅一个换版请求成功。对账回归还覆盖提交超时、重复回读、错误合约、内容损坏、单笔故障隔离、仅登记未审批和发布员停用。详见 [迁移测试](../../../tests/test_document_migration.py)、[工作流](../../../tests/test_member4_flow.py)、[联调边界](../../../tests/test_member4_integration.py)和[对账测试](../../../tests/test_ledger_sync.py)。

### 四节点复现

需要 Docker Desktop 的 Linux x86_64 容器、PowerShell 和首次下载所需的网络。以下命令在仓库根目录运行。已有验收报告请先另存，runner 会更新 `runtime/registry-results/registry.json`。脚本和合约产物由 3 号提供，详见[部署说明](../registry/README.md)。

```powershell
./chain/registry/prepare.ps1
New-Item -ItemType Directory -Force -Path build | Out-Null
Copy-Item docs/deliverables/registry/Registry.abi build/contracts_Registry_sol_Registry.abi
Copy-Item docs/deliverables/registry/Registry.bin build/contracts_Registry_sol_Registry.bin
$lab = @('compose','-p','campus-m4-68afdf4','-f','compose.registry.yaml')
docker @lab up -d --build --wait --wait-timeout 200 air db
docker @lab run --rm -T --no-deps runner
docker @lab restart air
docker @lab up -d --wait --wait-timeout 180 air db
docker @lab run --rm -T --no-deps runner python -m chain.registry.verify
docker @lab down
```

只复查原电脑上的交易时跳过部署验收命令 `docker @lab run --rm -T --no-deps runner`。保留节点卷和完整报告。新卷会产生独立的链数据，交易哈希会变化。仓库的 [验收摘要](air-summary.json) 只保留业务证据，不能替代 verify 需要的完整报告。

## 2026-12-21 联合验收结果

本机 Docker 运行四个真实 FISCO BCOS Air 节点。通过 FastAPI TestClient 调用业务接口，使用 PostgreSQL 17 与 pgvector。问答采用关键词检索和原文摘录，未调用外部模型。本次交易与 3 号先前归档的交易分属不同节点卷。

|场景|本轮结果|
|---|---|
|首版、换版、独立审核|区块 26–29 完成四笔交易。V2 处理中和待审时 Q05 返回 V1 的 10%。V2 通过后只返回 8%|
|引用与证据|区块 29 同一笔交易产生 V1 expired 和 V2 active。Q05、V01、B04 的交易哈希相同，Q06 结束事件携带该哈希。旧会话的两条失效来源隐藏原文|
|原件和差异|D06 返回完整 83 字节，D07 仅第二行变化。这里使用[三段固定样例](../../../tests/registry_sample.py)，HTTP 示例文件的变化在第一行|
|驳回与废止|区块 30–34 另完成五笔交易。V2 驳回时 V1 有效，V1 废止后 active 为 0|
|异常与重启|只改分块时文件摘要仍匹配，分块验证失败，学生不可见且 Q05 拒答。证书目录失效后核验和问答返回 503。重启节点后 node0、node2 都读回区块 29 的换版交易|

## 成员接入事项

|成员|可以直接使用的内容与需要补齐的条件|
|---|---|
|1 号|沿用身份迁移。发布员、独立审核员须属于文档机构。真实链模式下为两个用户分别设置已授权的 users.account。旧作者缺少稳定 ID 时保留历史署名|
|2、3 号|切换共用链时提供节点连接、TLS 挂载、链与群组、合约地址、部署高度和独立授权。API 与 worker 使用同一空业务库和部署配置。仅签名进程挂载密钥，勿提交证书、密钥或环境文件。详见[队列与复核](ledger.md)|
|5 号|已合入解析、会话和向量表。线上模型、嵌入服务和修订号由模型侧配置。Q03、Q05、Q06 共用 V01 核验，Q05 引用还要求已确认的审批事件。切换模型后按[向量迁移](../../数据库.md)重建|
|6 号|仅展示 visible 来源。历史引用失效时 text 为空且 verified=false，503 提示稍后再试。local 模式不展示交易链接|
|7 号|用 [workflow.http](workflow.http) 联调。每次写入后用 D04 刷新，processing 等待对账，failed 显示异常，confirmed 后仍须看业务状态。遇到 409 先刷新版本号|
|8 号|在独立 schema 或独立实验库运行。A、B 组可使用本地数据。C 组需独立合约、连接和实际实验记录。四节点功能验收不能替代三组对照结果|
|9 号|可引用上表与 [JSON 证据](air-summary.json) 说明换版、失效引用和篡改拒答。结论限单机四节点与离线摘录，未测多机容灾或线上模型效果|
