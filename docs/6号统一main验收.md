# 6 号统一 main 验收与成员更新接入

更新：2026-12-23（UTC+8）。基线 main@6287d0e。6 号上一轮 PR #17 已合并，本次在 feat/m6-main-v1-delivery 分支完成学生端收尾。

## 别人这次更新后，我能完成的工作

|成员已更新的内容|6 号这次落地的工作|
|---|---|
|4/5 号文档、会话、混合检索和 Q01–Q06 已合入 main；#21/#22 修复并贯通路由与核验|默认开发、生产构建及 Docker 改为 v1；旧后端需要显式选择 legacy，不再默认进入旧业务|
|2/3/4 号 Registry 签名、四节点、真实审核回执、Q/V 核验已接通|增加隔离四节点 HTTP 学生验收环境，用浏览器核对问答、原文、版本、审批交易和 B04；核验失败时不继续展示旧正文|
|7 号 P0/P1 及统一 main 复验已合入|继续复用 VersionBadge / TxDetail，回归两端并检查 390px 学生页面；沿用统一登录和权限|
|5 号已有 BGE/Qwen 的本机运行脚本与实测材料|增加 S01 只读运行信息：页面明确显示账本模式、生成模型配置及检索方式。未启用模型时直接写原文摘录，不把 SSE 当作模型已生成|
|8 号 #24 提供正式 A/B 实验执行器和证据|在统一 main 上回归实验接口与隔离规则，不把学生页面功能验收当作正式实验数据|

## 新增接口与视觉行为

S01：GET /api/v1/runtime，必须 Bearer 登录。返回：

```json
{"ledger":"local","generation":"extract","model":null,"retrieval":"keyword","embedding_model":null}
```

- ledger：local / fisco，反映服务端配置。
- generation：extract（未启用生成）、configured（生成配置完整）、incomplete（已启用但配置不完整）。model 只返回模型名。配置完整不代表服务在线，也不代表当前回答已生成；当前回答仍按 Answer.mode 展示。
- retrieval：keyword / hybrid；hybrid 返回 embedding_model。
- 不返回 API Key、服务地址、签名账户、密钥及证书路径；不额外调用模型或链探测健康。
- 配置读取失败后清除旧显示、保留 request_id 并允许重试。退出后清除显示。Mock 不调用新接口。

OpenAPI 两份快照、接口任务表、HTTP 模板和前端协作约定已同步。

## 运行与复现

普通后端继续使用项目根 Docker Compose，账本默认 local。先建立/准备真实账号及生效文档；前端 npm ci 后执行 npm run dev。npm run build 与 Docker 默认均构建 v1。dev:v1 / build:v1 保留为显式别名。旧后端使用 dev:legacy / build:legacy；不要混用。

旧 .env 或 frontend/.env.local 如有 VITE_STUDENT_API=legacy，会覆盖默认选择，需改为 v1 并重启/重建。令牌及模型密钥不能放入 VITE_*。

真实四节点学生验收仅使用独立测试项目，仓库根目录 PowerShell：

```powershell
npm ci
npm run build
./chain/registry/prepare.ps1
New-Item -ItemType Directory -Force build | Out-Null
Copy-Item docs/deliverables/registry/Registry.abi build/contracts_Registry_sol_Registry.abi
Copy-Item docs/deliverables/registry/Registry.bin build/contracts_Registry_sol_Registry.bin
# 项目名固定为本次独立验收，避免操作其他成员的实验卷。
docker compose -p campus-m6-current -f compose.registry.yaml -f compose.student-check.yaml up -d --build --wait air db
docker compose -p campus-m6-current -f compose.registry.yaml -f compose.student-check.yaml run -d --name campus-m6-student-check --no-deps runner
```

等 runtime/registry-results/student-fixture.json 出现后执行（首次需 npx playwright install chromium）：

```powershell
$env:M6_FIXTURE_STATE='runtime/registry-results/student-fixture.json'
$env:M6_EVIDENCE_DIR='runtime/m6-main-fisco'
$env:M6_CHAIN_FAULT_FLAG='runtime/registry-results/student-unavailable.flag'
$env:M6_RECORD_VIDEO='1'
node scripts/m6-live-browser.mjs
# 完成后先停止 fixture，使临时 schema 正常清理；保留卷即可复查真实交易。
docker stop --timeout 60 campus-m6-student-check
docker rm campus-m6-student-check
docker compose -p campus-m6-current -f compose.registry.yaml -f compose.student-check.yaml down
```

该环境只把 HTTP 映射到 127.0.0.1:18089；不发布节点 RPC 和数据库端口。fixture 仅在已有 check_lab 守卫允许的隔离网络中运行，创建临时业务 schema 和测试身份，通过正式队列以独立发布/审核账户签名，审批确认后才生效。Ctrl+C/正常停止时结束 worker 后清理 schema。签名文件和节点证书仅留专用 Docker 卷，均不提交。

故障文件仅由本隔离 fixture 消费：临时将证书目录设为不存在，使真实接口返回 503；移除后恢复。浏览器另注入一次 /runtime 503，只用于验证配置展示错误/重试；这项不作为真实链故障证据。

仅复现本地流程时继续使用 python -m scripts.m6_live_fixture 和 scripts/m6-live-browser.mjs；M6_WEB_URL 指向默认 npm run dev，M6_EVIDENCE_DIR 可另选输出目录。同一 fixture 每次只运行一遍，重跑需重启，避免重复文档数据。

## 验证结果与证据

|检查|结果|范围|
|---|---|---|
|类型检查 / 前端单元|通过，25 项|默认模式、配置解析/展示、SSE、请求、角色边界|
|浏览器 Mock 回归|34 项覆盖通过|首轮 33 项通过，首次冷加载首页超时的 1 项单独复测通过；未放宽超时或修改断言|
|后端回归|93 项通过|统一 main，独立 PostgreSQL17/pgvector，包含新增 4 项运行接口测试|
|生产构建|默认 v1 与显式 legacy 通过|兼容模式仍可显式选择|
|默认 v1 本地 HTTP|9 项通过|三角色发布/审核/问答/历史/配置错误重试，local/extract|
|生产网页 + 真实四节点|12 项通过|真实签名、独立审批、V1/V2、V01–V03/B04、SSE、历史失效、证书故障恢复、停库、390px|

归档：[本地结果](deliverables/student-main/local/result.json) · [四节点结果](deliverables/student-main/fisco/result.json) · [真实审核回执](deliverables/student-main/fisco/v1-transaction.png) · [V2 回答](deliverables/student-main/fisco/v2-answer.png) · [移动页面](deliverables/student-main/fisco/student-mobile.png) · [证书不可用](deliverables/student-main/fisco/chain-unavailable.png) · [恢复](deliverables/student-main/fisco/chain-recovered.png) · [真实学生流程录屏](deliverables/student-main/fisco/student-workflow.webm)。

四节点运行使用 Registry 合约 0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1，首版审批交易 0x1b5e0e27430dfb43c37c1dd8427c1221500389b1a874fbfa5b665b6029593b44，区块 #13。节点仍是本机独立实验卷，不是团队多机部署；所有问答是 extract，不计作真实 Qwen 或嵌入效果实测。配置 503 的 UI 故障注入与链证书故障在上文已分别标明。

## 仍需谁提供什么

- 5 号：将获准的模型/嵌入服务部署为持续可访问服务，提供给后端 LLM_* / EMBEDDING_* 配置及索引修订。本次没有下载或运行 BGE/Qwen 权重，不计作真实 generated 验收。页面能显示实际配置，服务就绪后可用相同流程复验 Q05/Q06。
- 1/2/3/4 号：本机隔离链能验收不等于团队共用环境已部署。共用时仍需同一业务库绑定、合约/部署高度、TLS 和已授权的独立角色账户，API 与对账 worker 使用同一配置。6 号消费现有接口，无需各成员重写学生页面。
- 7 号：默认 v1 和运行配置是两端共享改动；沿用 S01、SourceDrawer、VersionBadge / TxDetail。其管理端差异/账户/实验功能保持由 7 号维护。
- 8/9 号：可使用本次页面、录屏与功能证据；正式模型效果/链性能结论仍以各自实验数据为准。
