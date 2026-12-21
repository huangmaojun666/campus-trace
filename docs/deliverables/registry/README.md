# 3 号 · 本机四节点验收与复查

2026-12-20 在 Docker Desktop 的 Linux x86_64 容器内运行四个 FISCO BCOS Air 3.17.0 进程，使用非国密 EVM、Solidity 0.6.12 和 C SDK 3.7.0。教务处的 node0、node1 和学生处的 node2、node3 分别使用两个机构的 CA。四个节点均能连接其余三个节点。本次验收使用本机同一台电脑，尚未接入团队测试链。

[完整证据](registry.json)包含两次部署、角色授权、九笔业务操作、权限反例、两机构独立查询结果、三段证明及 API 返回。合约产物为 [ABI](Registry.abi) 和 [BIN](Registry.bin)，SHA-256 见证据中的 `registry.sha256`。地址和交易只在生成证据的原节点卷上可复查。

|项目|归档结果|
|---|---|
|链与群组|chain0 / group0|
|主合约| `0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1` |
|独立实验合约| `0x37a44585bf1e9618fdb4c62c4c96189a07dd4b48` |
|换版文档| `dfaeabdc232643b8817fbbad9e137085` |
|换版区块|#30，2026-12-20 06:21:54.483 UTC|
|换版交易| `0x5d46d850bf116e7d1d84c86caa82fb424b97d07eaa5b88dccc984b39511ae71b` |
|归档时高度|四个节点均为 35，后续运行会继续增长|

## 可用于答辩的结果

- 区块 27–30 完成首版登记、审批、第二版登记和审批。最后一笔交易依次产生 V1 已替换和 V2 通过两条 Changed。node0、node2 分别核对交易、区块、文档归属、三项摘要及状态。重启后两个节点再次读回相同结果。
- 区块 31–35 验证另一份文档的第二版被驳回后第一版仍有效，废止第一版后 active 为 0。实验合约在区块 22 和 25 拒绝无权登记和双角色发布者自审，失败回执均无状态变更事件。
- V01 核对文件、分块、元数据、发布及审核身份。V02 三段逐段验证成功。V03 按倒序列出五条事件，学生端隐藏签名地址。B04 能查看已公开的换版凭证，学生访问待审登记及驳回回执返回 404。
- 问答使用离线原文摘录。第二版待审时引用前 10%，批准后引用前 8%。仅改动数据库片段至前 90% 时原文件摘要仍匹配，V01 返回 `chunk_mismatch`，V02 证明失败，学生端检索无来源。模拟证书目录丢失时核验、文档列表、链概览和问答返回 503。
- 无哈希回读按合约、签名人、文档、版本与事件定位登记交易。重复调用对账不会重发。真实事件按区块时间写入 PostgreSQL，与版本状态在同一事务内提交。更换合约或切回本地模式时拒绝混用已绑定的数据库。

## 在原电脑只读复查

在仓库根目录执行。保留原 Docker 卷即可，复查不需要业务库中的临时用户。以下命令读取随仓库归档的区块 30 证据。

```powershell
docker compose -f compose.registry.yaml up -d --wait air db
docker compose -f compose.registry.yaml run --rm -T --no-deps -v ./docs/deliverables/registry:/reference:ro runner python -m chain.registry.verify /reference/registry.json
docker compose -f compose.registry.yaml down
```

## 在新电脑复现或新增一轮

Windows PowerShell 或 PowerShell 7，Docker Desktop 使用 Linux 容器。首次下载工具和构建镜像需要网络。准备脚本固定五个上游文件的版本与 SHA-256。可以使用归档产物，或安装项目依赖后用 `npm run contract` 从源代码重新编译。编译器元数据会受源文件换行影响，已有卷会拒绝混用不同的编译产物。

```powershell
./chain/registry/prepare.ps1
New-Item -ItemType Directory -Force -Path build | Out-Null
Copy-Item docs/deliverables/registry/Registry.abi build/contracts_Registry_sol_Registry.abi
Copy-Item docs/deliverables/registry/Registry.bin build/contracts_Registry_sol_Registry.bin
docker compose -f compose.registry.yaml up -d --build --wait air db
docker compose -f compose.registry.yaml run --rm -T --no-deps runner
docker compose -f compose.registry.yaml run --rm -T --no-deps runner python -m chain.registry.verify
docker compose -f compose.registry.yaml down
```

首次运行创建隔离数据库和节点卷，部署两份合约。再次运行沿用部署，生成新文档和交易，输出覆盖 `runtime/registry-results/registry.json`，不修改归档。看到两个节点分别打印 PASS 即完成复查。请保留卷，删除卷后原交易无法恢复。

## 接入与测试范围

- [验收入口](../../../chain/registry/acceptance.py) 用 FastAPI TestClient 访问真实路由，每轮创建临时 PostgreSQL schema 并在结束时回收。签名账户、节点数据、CA 和 SDK 密钥保存在本机 Docker 卷，容器网络不对外发布端口。此流程不提供常驻网页或可长期登录的测试用户。
- [签名及查询](../../../backend/air.py) 通过双向 TLS 验证节点证书，发布账户使用 node2，审核账户使用 node0。[同步入口](../../../chain/registry/sync.py) 在服务端按绑定账户选取固定文件，处理一轮 processing 操作。未知提交结果仅回读，缺少哈希时扫描区间上限为部署高度之后 2000 个块。请勿将实验私钥用于团队环境。
- 默认开发服务保持 local。真实模式使用专用镜像，配置 `LEDGER_MODE=fisco`、`FISCO_CONTRACT`、`FISCO_REGISTRY_BLOCK` 和 [Compose](../../../compose.registry.yaml) 中的链、证书、SDK 与数据库变量。仅签名进程需要 `FISCO_KEYS` 下的 `registry-publisher.key`、`registry-reviewer.key` 两个非国密十六进制账户文件。使用 v1 文档写入接口，完成一轮对账后才确认。切换到团队环境前仍需 2 号提供授权连接方式，重新部署、授权和采集交易。
- 回归结果包括 66 个后端测试、1 个跨模块工作流测试、6 个节点故障演练单元测试。另执行了 `experiments.smoke`。故障演练单元测试使用模拟节点，真实链验收覆盖证书不可用和整组重启，未进行多机容灾或性能测量。

更多接口约定和状态图见[3 号联调与验收](../../3号联调与验收.md)。
