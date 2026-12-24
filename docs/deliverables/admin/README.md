# 7 号管理端验收

2026-12-22 已将 7 号 P1 交付（D06 原件下载、D07 版本对比、A05/A06 链账户地址与验收材料）合入 `main@2bfcff4`，并在统一 `main` 上完成复验，见[统一 main 复验记录](evidence/final/README.md)。可先看[版本差异截图](evidence/p1/compare.png)、[完整演示路径](documents.md)和[给 9 号的答辩材料](defense.md)。

管理页面使用 `/api/v1`。以下记录包含历史独立环境验收和合入 `main` 后的统一复验，均未连接业务库。

| 环境 | 实际验证范围 |
| --- | --- |
| **统一 main@2bfcff4（2026-12-22）** | PostgreSQL 17、pgvector、local、原文摘录的同一 HTTP 服务：管理端与跨角色浏览器复验；同一提交的四节点 FISCO 验收、A/B 实验与 CSV；干净工作目录 Docker 构建。详见[final](evidence/final/README.md) |
| [联合候选 ed37cca](https://github.com/huangmaojun666/campus-trace/tree/ed37cca) | PostgreSQL 17、pgvector、local、原文摘录。四角色、换版、异常、片段变化、实验接口和 CSV。本次在同一后端版本复验 A05/A06、D06/D07 |
| [四节点环境 cead68b](https://github.com/huangmaojun666/campus-trace/tree/cead68b) | 单机 FISCO BCOS Air，两个机构各两节点，独立 Registry。发布、审核、核验、真实回执、证书不可用及恢复 |

## 复现管理端与学生端联调

1. 在独立目录按 [6 号联合联调步骤](https://github.com/huangmaojun666/campus-trace/blob/ed37cca/docs/6号联调复核与剩余工作.md) 启动专用测试库和 `python -m scripts.m6_live_fixture --port 18088`。该服务固定使用本地账本。管理端可在本分支根目录设置 PowerShell 环境变量 `$env:VITE_API_TARGET='http://127.0.0.1:18088'` 后运行 `npm run dev -- --port 4181 --strictPort`。学生端用联合候选的 `npm run dev:v1`，指向同一服务。测试身份仅由隔离环境提供。
2. 依照[文档换版步骤](documents.md)在不同浏览器上下文登录。发布员建库、上传含三段文字的 V1，独立审核员批准。换版前后核对学生答案和版本事件。另测 V2 驳回、废止、禁用与恢复知识库。管理员无发布、审核权。对同一文档并发提交新版时，后一次应显示 409 及请求编号，重新读取列表且不重发。
3. 从版本历史选择「核验 V2」。依次切换片段，核对正文、叶哈希、每层方向和证明根。V1 即使片段证明通过也不能作为现行依据。在隔离库仅改动已通过版本的片段，原文件摘要仍通过，分块根和证明失败，学生问答拒答且无来源。恢复原片段后重新核验。
4. 管理员打开实验对比，保留默认 A/B、六场景、三轮。核对 36 × 2 × 3 = 216 条记录、27 列 CSV、12 组统计以及同题同轮的答案和引用。勾选 C 组单独验证失败处理。当前实验服务会先返回 202，随后任务失败，页面显示原因并隐藏导出，直接导出返回 409。C 组不计为零分，也没有使用模拟值补齐。

## 复现真实链核对

按 [3 号四节点说明](https://github.com/huangmaojun666/campus-trace/blob/cead68b/docs/deliverables/registry/README.md) 创建独立节点卷、合约与测试库。原验收脚本采用临时 TestClient。浏览器验收需另行启动可访问的 FastAPI 服务。本轮在临时 runner 内沿用 `chain.registry.acceptance` 的部署、隔离 schema 和角色账户绑定，使用 Uvicorn 提供 API，仅在宿主机回环地址映射端口。服务端在有待确认操作时运行 `chain.registry.sync.run_once()`。前端只调用业务接口并轮询 D04。

1. 用这个服务分别配置管理端与学生来源页的 `VITE_API_TARGET`。发布员登记 V1 和 V2，审核员分别批准。待确认时禁止重复写入。版本事件按时间倒序展示，换版交易内按链上顺序展示「V1 已替换 → V2 通过」。
2. 在版本核验、链浏览器、学生来源详情核对同一笔交易。学生使用 V2 第 2 段，仅请求一次 B04，发起人显示为审核员。管理员查看节点页确认四节点在线，每个节点三个连接。
3. 本轮独立环境的文档 ID 为 `b57bb13a0ce843c18072baac2fbf2cf9`，换版交易为 `0xa34a1a64a8f161d1cd30fea1f246c28c06a6998b6694fba9cdfbdafbdce3668b`。node0 和 node2 独立回读的区块 #7、区块哈希、回执、版本及三项摘要一致。重新部署请使用新环境实际产生的交易。
4. 仅在隔离服务暂时指向不可用的证书目录，点击「重新核验」并刷新链浏览器。503 后应清除旧的成功结果，保留请求编号。恢复证书配置后重试。此项覆盖证书不可用，未模拟物理主机故障。

上述 cead68b 历史环境未部署团队共享链、在线生成模型或 C 组实验服务；该轮学生检索使用 3 号后端的 `/api/ask`，学生来源与管理端核验使用 v1。

## 统一 main 复验（2026-12-22）

在 `main@2bfcff4` 的同一提交上完成以下收口，证据与复现命令见 [evidence/final](evidence/final/README.md)：

- **统一 HTTP 跨角色流程**：同一 FastAPI + PostgreSQL 17 服务完成发布 V1 → 独立审核 → 学生 Q05/Q06 引用 V1 → V2 待审仍引用 V1 → 批准 V2 后只引用 V2 → 旧引用失效不重放 → 历史会话与停用知识库；7 项通过，见[cross-role-result.json](evidence/final/cross-role-result.json)。
- **管理端真实接口**：同一服务上验证角色按钮与非法审核 403、D06 原件逐字节一致、D07 对比高亮与交换、版本核验、旧版核验/原件 404、学生差异 403、链账户绑定及重复地址 409 请求编号；6 项通过，见[result.json](evidence/final/result.json)和 [final-compare.png](evidence/final/final-compare.png)、[final-accounts.png](evidence/final/final-accounts.png)、[final-account-conflict.png](evidence/final/final-account-conflict.png)。
- **四节点 FISCO 验收**：在当前 `main` 构建四节点镜像并运行 `chain.registry.acceptance` 通过。合约 `0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`，验收文档 `6793c81c6b354f62a8dcea0e191cbfde`；换版交易位于区块 #15，交易 `0x5aab6535b7489d2f2e8a9a864b63ac7c1db642bf5cfcbad6f6f19cf4bfcb4940`，事件为 V1 已替换 → V2 通过；node0 与 node2 回读一致。Q05 待审时 10%、批准后 8%，与 V01/B04/Q06 哈希一致；节点 4 个在线、每节点 3 连接；篡改片段拒答、证书不可用 503。见 [registry-summary.json](evidence/final/registry-summary.json) 与 [registry-full.json](evidence/final/registry-full.json)。本轮为单机双机构四节点，未部署团队共享链或在线模型；界面层四节点截图沿用 [P0 记录](evidence/p0/README.md)，当前 `main` 的真实回执链路由上述验收脚本覆盖。
- **状态与错误处理**：后端对账流程在当前 `main` 的验收中覆盖 `processing` → `confirmed`；管理端 `processing` / `failed` / `confirmed` 与 409 刷新由 24 项 Mock 浏览器回归覆盖（`npm run test:e2e -- admin` 全部通过）。
- **实验接口**：同一后端 A/B 默认配置得到 216 条样本、12 组统计、27 列 CSV；C 组仍被 8 号服务阻塞，页面与接口按失败处理且禁止导出（409），未用模拟结果补齐。见 [experiments-summary.json](evidence/final/experiments-summary.json)。
- **干净工作目录 Docker 构建**：在独立 worktree `2bfcff4` 中 `docker build --target web --build-arg VITE_STUDENT_API=v1` 与完整镜像构建均通过；同时 `npm run typecheck`、`npm test`（22 项）、`npm run build` 通过。
- **正式构建 Mock 情况**：正式构建不启用 Mock，所有管理端接口均调用 `/api/v1`。Mock 仅用于 `dev:mock` 交互与故障演示/回归（覆盖 A01–A09、M01–M02、K01–K05、D01–D08、V01–V03、B01–B04、E01–E04 的正常、空、失败、待确认等状态）；文档 Mock 中 PDF/DOCX 只演示上传登记，C 组真实链结果不模拟。

## 演示步骤

1. 按[项目说明](../../../README.md)启动独立测试环境，首次设置 INITIAL_ADMIN_PASSWORD，用 admin 登录。打开 [管理概览](http://127.0.0.1:8080/#/admin/overview)，切换 7、14、30 天。文档和片段为当前总量，其余指标按时段统计，趋势按后端 UTC 日界线分组。
2. 打开 [账号与机构](http://127.0.0.1:8080/#/admin/users)，在机构管理中新建测试学院。在账号管理中新建发布员并绑定该机构，按角色查询，再编辑为审核员，停用并启用账号。当前管理员的编辑、停用和本机构的停用按钮不可用。链账户可选填，详见[地址绑定与复验](evidence/p1/README.md)。
3. 停用再启用测试学院。停用会清除该机构所有会话，编辑账号也会清除该账号的会话。只在独立环境演示。
4. 打开 [审计日志](http://127.0.0.1:8080/#/admin/audit-logs)，选择 admin，起止日期都填当天，粘贴机构 ID 作为目标。应有创建、停用、启用三条记录，逐条核对结果和请求编号。结束日包含全天，按 UTC+8 次日零时排除上界。
5. 故障演示运行 `npm run dev:mock`，用 admin 和任意非空密码登录。顶部切换到断链，统计保留，节点区域提供请求编号与重试。切到服务失败，再切回正常。Mock 数据仅在当前页面生命周期内有效。

## 接口接通表

以下路径均带 `/api/v1` 前缀。真实联调使用本地 FastAPI 和隔离 PostgreSQL，测试账号及机构均为临时数据。

| 接口 | 结果 |
| --- | --- |
| A01–A03 登录、身份恢复、退出 | 复用 6 号共享登录态，登录已实测，身份恢复有 Mock 回归 |
| A04–A06 账号 | 列表、新建、绑定机构、改角色、启停。公开链地址可绑定、展开、复制和更换。重复绑定 409，不支持清空解绑 |
| A07–A09 机构 | 选择、新建、编辑、启停。已实测列表、新建、启停 |
| M01 概览 | 已接通，空库返回零值，核验率在无分母时不显示百分比 |
| M02 审计 | 已实测操作人、时间段、目标组合筛选。按用户 ID 查到建号和更换地址记录 |
| K01–K05、D01–D05、D08 | 真实建库、上传、换版、驳回和废止。跨机构写入及自审 403，学生读取待审正文 404，非空删库和重复换版 409 |
| D06 原件、D07 差异 | 真实 TXT、MD、PDF、DOCX 下载逐字节核对，验证条文增删改、两版相同、反向对比、跨机构 404、校验失败 409 和恢复 |
| V01–V03 | 本地与四节点核验、切换片段、事件倒序、旧版不可引用及 503 重试 |
| B01–B04 | 真实网络、节点、区块及回执。节点页限管理员。本地模式不请求虚拟回执 |
| E01–E04 | A/B 提交、轮询、历史及 CSV 实测。C 组只验失败路径；真实链实验待 8 号接入 |

## 验收材料

- [统一 main 复验](evidence/final/README.md)：当前 `main` 的跨角色结果、管理端真实接口截图、四节点验收摘要、实验接口摘要与 Docker 构建记录。
- [P0 的 20 张截图](evidence/p0/README.md)覆盖四角色、链上回执、故障与 A/B 预试。[P1 的 8 张截图](evidence/p1/README.md)覆盖下载入口、两版对比、窄屏、校验失败、账户地址和冲突。
- 真实接口截图包括[概览](overview.png)、[账号](users.png)、[机构](orgs.png)、[审计](audit.png)和[手机概览](mobile.png)。顶部 v0 指学生业务适配，管理接口使用 v1。
- [Mock 概览和节点](overview-mock.png)及[断链、失败与恢复录屏](failure-mock.webm)均使用模拟数据。
- 自动化验证使用 `npm run typecheck`、`npm test`、`npm run build` 和 `npm run test:e2e`。

针对性回归位于 [frontend/e2e/admin](../../../frontend/e2e/admin/)。显式 Mock 可用 `npm run test:e2e -- admin` 验证交互，含 390px 窄屏。全量浏览器用例会生成学生端截图，建议在独立目录执行。

## 仍需外部环境配合

- 8 号实验服务尚未接通 C 组：当前 `experiments/core.py` 对 `chain` 组明确失败，7 号只验证了 A/B 与 C 组失败路径。接入后按相同配置重跑 A/B/C，逐题逐轮核对页面、引用分母和 CSV，再交 9 号复核。
- 团队共享链和在线生成模型仍需 2/3/4/5 号部署；当前统一复验使用本地账本/原文摘录，四节点为独立单机双机构验收。正式演示如需共享链或在线模型，部署后需按 [workflow.http](../member4/workflow.http) 再核对回执、核验和实验页面。
