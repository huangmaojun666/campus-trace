# 2 号交付 · 双机构联盟链与故障恢复

**12 月 24 日，B01–B04 已完成本机接口和页面验收。** 使用完整版 `campus-full`，学生端 V2 引用与管理端区块 7 的审批交易一致。教务处 node0 和学生处 node2 独立回读四笔业务交易，重启后区块哈希、交易和版本状态保持一致。

[完整版操作与证据](full/README.md) · [个人贡献和答辩提纲](defense.md) · [C 组样例与正式测量](experiment/README.md) · [接口任务表](../../接口任务表.csv)

|用途|对应环境|证据|
|---|---|---|
|现场演示|12 月 24 日，完整版 Docker 独立卷|[四节点在线](full/nodes.png)、[区块与换版回执](full/chain.png)、[学生查看审批凭证](full/source.png)|
|C 组实验交接|12 月 23 日，2 号独立实验卷|[五笔交易和三条证明](experiment/chain-check.json)|
|正式结果|12 月 24 日，8 号批次 `exp-de3c01a5ad04`|[324 条三组结果](../../../experiments/formal/evidence-chain/README.md)，C 组 108 条均判对|
|故障演示|12 月 19 日，WSL 独立网络|[四阶段原始记录](result.json)，下文为该次实验详情|

同一合约地址可能出现在不同的独立网络中。复核时先确定部署交易和数据卷，再按该环境的审批哈希查询。

## WSL 历史查询实验

2026 年 12 月 19 日，教务处和学生处的四个节点完成了同一笔 HelloWorld 部署交易的查询实验。停止学生处 node3 后，管理端的四个查询接口仍能读取历史数据。停止全部节点后，四个接口均明确报告链不可用。重启后，原交易所在区块的哈希与故障前一致。

[网络拓扑](../../chain-topology.svg) · [机构切换日志](agencies-switch.png) · [部署与联调](../../2号链查询联调.md) · [逐项请求记录](result.md) · [四阶段数据](result.json)

## 实验条件

一台 Windows 电脑运行 WSL 2 Ubuntu 24.04，FISCO BCOS Air 3.17.0 的四个节点分别作为 Linux 进程运行。Docker Compose 运行应用和 PostgreSQL。两机构各使用自己的 CA 与 SDK 证书，节点互信。链为 `chain0`，群组为 `group0`，非国密模式。

|机构|节点|共识 ID 前 12 位|RPC|P2P|
|---|---|---|---:|---:|
|教务处|node0|`0c61af34b8aa`|20200|30300|
|教务处|node1|`87dffc1b4be5`|20201|30301|
|学生处|node2|`5e4851162cc7`|20202|30302|
|学生处|node3|`bc94edf95a1c`|20203|30303|

## 两机构独立回读

[教务处控制台](node0.png)和[学生处控制台](node2.png)分别使用本机构的 SDK 证书。两个控制台的单端点配置由 [switch_agencies.py](../../../chain/network/switch_agencies.py) 生成。证书切换输出见 [机构切换日志](agencies-switch.png)：该记录显示 node0、node1 属教务处，node2、node3 属学生处，RPC 证书匹配且 WebSocket 握手通过；两张控制台截图是在切换后分别从 `console-node0` 和 `console-node2` 运行得到的。用 [check_queries.py](../../../chain/network/check_queries.py) 可以分别指定 node0、node2 为唯一查询节点，复核相同交易及所在区块。

|核对项|两端共同结果|
|---|---|
|共识列表|同一组 4 个节点，权重各为 1|
|合约地址|`0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`|
|部署交易哈希|`0x7bb2341d373b05b6d061a57b8d0ed8d5653766227b8b89b540c137c72806033f`|
|部署回执|区块 1，status 为 0，events 为空|
|区块 1 哈希，故障实验核对项|`0x94d55471baa76b8c48d7709de0cb9f647b937b4f27cabeb9f5a79961b1fb2b07`|
|区块 2 哈希，控制台截图核对项|`0x2d24c451f10bb54f241a63ee08224ed2f55c6bb415aaadd880683cbde6fc029a`|
|合约 get 返回值|`Campus-Trace`|

部署交易进入区块 1，随后写入字符串时链高度升至 2。复查时按交易哈希定位部署记录，避免把当前链高度当作部署区块号。

## 部署与交易证据

2026-12-19 的操作顺序为：启动四节点、部署 HelloWorld、写入 `Campus-Trace`、切换两机构证书、分别从教务处和学生处控制台回读。本文所用截图中的本机用户名和路径已裁去或隐藏。

- [四节点启动、端口与心跳](nodes-start.png)
- [共识节点与群组配置](consensus-nodes.png)
- [HelloWorld 部署](helloworld-deploy.png)
- [写入 Campus-Trace](helloworld-set.png)
- [部署交易完整回执（JSON）](deployment-receipt.json)

## 故障实验

[实验脚本](../../../chain/network/fault_drill.py) 在 Ubuntu 中控制节点进程，从运行中的 app 容器以管理员身份访问 FastAPI。B01 查询概览，B02 查询拓扑，B03 查询目标区块，B04 核对交易。下表记录每阶段最终保留的一组响应，时间取阶段开始时刻，已从 UTC 换算为北京时间。

|时间|阶段|运行节点数|节点间连接数|链高度|B01|B02|B03|B04|
|---|---|---:|---:|---:|---:|---:|---:|---:|
|15:30:05|正常|4|6|2|200|200|200|200|
|15:30:08|停止 node3|3|3|2|200|200|200|200|
|15:30:13|全部停止|0|—|—|503|503|503|503|
|15:30:21|恢复|4|6|2|200|200|200|200|

- 单节点离线时，B02 仍保留 node3，返回 `online=false`、`height=-1` 和空对端列表。其余三个节点各连接另外两个节点。
- 全部离线时，本机运行进程数为 0。四个接口均返回 `CHAIN_UNAVAILABLE`，此时无法从应用获取拓扑或高度。可用请求编号 `89c5fada075a41da91698dadee3482a2` 在两份记录中复查 B01。
- 恢复后，每个节点重新连到三个对端。正常、单节点离线、恢复三个阶段的链高度均为 2，交易总数均为 2，部署交易均指向区块 1 和同一个合约地址。

**结论范围**　本次实验验证了单节点进程停止时的历史查询、全部节点停止时的错误处理，以及重启后目标交易的一致性。没有发送新交易，也没有模拟物理主机故障。阶段开始时间不能用来计算恢复耗时。HelloWorld 不产生 Registry 的登记和审核事件。

## 12 月 19 日验证记录

- 离线测试 21 项通过，其中链接口单元测试 12/12；原有注册接口测试 3 项通过。
- OpenAPI 字段及路径一致性检查通过；2026-12-19 提交前复核，运行中应用的 `/openapi.json` 与 `docs/openapi.json` 完全一致（17 个路径）。
- Docker Compose 配置检查通过；真实 Docker 环境中 PostgreSQL 17 和 FastAPI 健康，Vue 首页可访问。
- 真实链 B01–B04 经管理员登录验证通过；未登录返回 401，管理员登录、退出均返回 200。
- 四阶段故障实验通过；`result.json` 与 `result.md` 的 16 个请求编号逐条一致。

## 跨成员交付

- **3、4 号**　[Registry 证据](../registry/README.md)和[文档集成记录](../member4/integration.md)可与[本次双机构回读](full/verification.json)分别复核。每组使用其自身的交易哈希。
- **6、7 号**　已在完整版页面查看学生引用、管理端节点和链浏览器。详见[验收步骤](full/README.md)及[此前联合验收](../admin/evidence/final/README.md)。
- **8 号**　已交付独立实验环境和三段样例，正式链适配与 A/B/C 测量由 8 号完成。见[正式运行记录](../../../experiments/formal/evidence-chain/run-metadata.md)。
- **1、9 号**　[讲稿和问答](defense.md)包含可投屏的本机演示顺序、研究结论和故障边界。第二台机器需使用自己的交易哈希。
