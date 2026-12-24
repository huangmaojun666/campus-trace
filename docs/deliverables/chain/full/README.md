# 完整版四节点验收 · 2026-12-24

在同一份奖学金办法下，首版生效后学生得到“专业前 10%”的回答。上传 V2 后，待审期间的回答仍引用 V1。独立审核员批准 V2 后，回答变为“专业前 8%”，指向区块 7。重启整个项目后再次提问，答案和审批哈希保持一致。

[节点页](nodes.png) · [管理端回执和区块](chain.png) · [学生引用和证明路径](source.png) · [接口与两机构原始数据](verification.json)

## 环境与范围

- 基于 `main@a138ecf` 和本次完整版 CPU 推理调整。单机 Docker Desktop，Compose 项目 `campus-full`，FISCO BCOS Air 3.17.0，chain0 / group0。教务处 node0、node1 和学生处 node2、node3 使用各自的机构证书。四节点运行在同一个 air 容器内。
- 前端用 Vite 构建。Registry 由 Solidity 0.6.12 从本机源码编译，核对部署交易 input 与编译字节码一致。数据库使用 PostgreSQL 和 pgvector。测试使用本地 BGE 与 Qwen，四个账号分别经 HTTP 登录。没有将口令、令牌或私钥写入证据。
- 首次下载的 PyTorch 包未通过校验，分段重取官方 CPU 包并按原 SHA-256 核对。Qwen 的 tokenizer.json 取自同版本官方仓库，词表与 151,387 条合并规则均与 ModelScope 文件一致。两份权重通过仓库哈希检查。镜像利用本机依赖缓存构建，验证了 `full.ps1 start`、`stop` 和再次启动。未验证空缓存机器首次一键构建。
- 本机初始 BF16 模式下连续两次提问返回 502。完整版增加 `--qwen-cpu-fp32` 后在原超时和引用规则下通过下述流程。仅影响完整版 CPU 运行时的 Qwen 精度，增加内存用量。实验批次和归档结果未改动。

## 现场复查

1. 启动 Docker Desktop 后从仓库根目录运行 [start-full.cmd](../../../../start-full.cmd)。检查 `./full.ps1 status` 中 air、db、models、runner 全部 healthy。打开 [知源](http://127.0.0.1:18089/)，本机随机初始密码见 `runtime/full/accounts.json`，演示时不要投屏这个文件。
2. 本机已保留“奖学金 · 四节点验收”库。用 student 提问“奖学金申请成绩排名上限是多少？”，点引用，核对 V2 第 1 段、片段证明、审核员和交易哈希。用 admin 打开[节点状态](http://127.0.0.1:18089/#/admin/nodes)及[链浏览器](http://127.0.0.1:18089/#/admin/chain)，查高度 7 和下方交易。不同角色用不同浏览器会话。
3. 在全新卷复现时，用 publisher 新建知识库、上传[首版](../../member4/award-v1.txt)，reviewer 批准。再在同一文档提交[新版](../../member4/award-v2.txt)，分别在批准前后提问。每笔业务操作都等待同步确认。新卷的交易、区块号和账号以现场结果为准。
4. 运行 [stop-full.cmd](../../../../stop-full.cmd) 后重新启动。登录复核回答、交易和区块哈希。不删除数据卷。若需要演示全停，使用[独立 WSL 故障记录](../result.md)，避免中断课堂演示。

## 本机核对值

|操作|区块|回执事件|学生查该交易|
|---|---:|---|---|
|登记首版|4|V1 登记|404|
|批准首版|5|V1 通过|200，审核员|
|登记新版|6|V2 登记|404|
|批准新版|7|V1 已替换 → V2 通过|200，审核员|

|定位项|值|
|---|---|
|部署交易| `0xebbe0525ee8d136daa5d34ed1d357f08aa3c34f2bd488702b7b7ae046cc32dbb` |
|V2 审批交易| `0xdfccbea247d5bdc25a68b526ce3822a494ab18ee81e1d5a10f17c02e06121ea3` |
|区块 7 哈希| `0x1638f9afb7907ded9d692242fc85f9fd8aa4a0ad9d38e86e488c79f1eee4c689` |

## 验收依据

|检查|观测结果|verification.json 中的定位|
|---|---|---|
|B01 概览|匿名 401。四节点在线，重启前后高度 7、交易 7 笔|http.negative、http.before_restart、http.after_restart|
|B02 节点|管理员可见四个节点，各有三个对端，其余三角色均为 403|roles、http.after_restart.nodes|
|B03 区块|管理员、发布员、审核员可查，学生 403。倒序前三块 7、6、5。查询 8 得空页，负数返回 422|roles.latest、http.transactions、http.negative|
|B04 回执|四笔业务交易的区块归属、事件顺序及签名角色均通过。学生看不到登记，公开审批显示审核员|http.transactions、rpc_before、rpc_after|
|跨机构复查|两次分别只连接 node0 和 node2。两个节点的记录完全相同，重启后仍为 V1 expired、V2 active|rpc_before.node0、rpc_before.node2 及 rpc_after 对应字段|
|核验与问答|V2 文件、分块根、元数据、发布者与审批有效，三段证明通过。生成答案和核验结果指向同一审批交易。询问毕业典礼场馆时拒答且来源为空|http.proofs、http.recheck_verification、http.pending_v2、http.after_restart_v2、http.unknown|

浏览器使用 Playwright 和 Edge 实测管理端节点、区块与回执，以及学生提问、打开 V2 引用和同笔脱敏交易。上传、审批、异常权限通过真实 HTTP 接口验证。链查询、故障演练与实验模块共 26 项回归通过，运行中的最新版容器另复查其中 18 项链相关测试。故障演练单测使用模拟节点，真实进程停机证据来自 12 月 19 日的独立实验。
