# 7 号统一 main 复验记录

2026 年 12 月 22 日，在合并 7 号 P1 交付后的 `main@2bfcff4` 上完成统一环境复验。复验未连接业务库，使用临时 PostgreSQL schema 与隔离 FISCO 四节点卷；不发送外部模型请求。

## 本轮结果

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 静态与构建 | `npm run typecheck`、`npm test`（22 项）、`npm run build` 通过 | 本文件下方命令 |
| 干净工作目录 Docker 构建 | 在独立 worktree `2bfcff4` 中完整镜像与 `web` 阶段均构建通过，`VITE_STUDENT_API=v1` | 本文件下方命令与摘要 |
| 管理端 Mock 浏览器回归 | `npm run test:e2e -- admin` 24 项通过，含 390px 窄屏、权限、409、待确认、失败与恢复 | [P1 说明](../p1/README.md) |
| 统一 main 本地 HTTP 联调 | 同一 FastAPI + PostgreSQL 17 + pgvector 服务完成发布、独立审核、学生 v1 问答与回执边界检查 | [result.json](result.json) · [cross-role-result.json](cross-role-result.json) |
| 统一 main 四节点 FISCO 验收 | `chain.registry.acceptance` 通过；发布、审批、换版、Q05/Q06、V01–V03、B01–B04 使用同一业务库与同一合约 | [registry-summary.json](registry-summary.json) · [registry-full.json](registry-full.json) |
| 实验接口 | 统一后端的 A/B：216 条样本、12 组统计、27 列 CSV；C 组按真实状态失败且导出 409 | [experiments-summary.json](experiments-summary.json) |

## 管理端与跨角色浏览器复验

服务启动方式沿用 [6 号联调 fixture](../../../../../scripts/m6_live_fixture.py)：PostgreSQL 17（pgvector 镜像）、`LEDGER_MODE=local`、`LLM_API_KEY` 和 `EMBEDDING_BASE_URL` 为空，固定使用原文摘录。前端用 `npm run dev:v1` 指向同一 fixture。

- [final-compare.png](final-compare.png)：版本历史中 V1 已替换、V2 已生效；D07 版本对比突出 10% 与 8%，交换方向正常。
- [final-accounts.png](final-accounts.png)：管理员为发布员绑定并展开核对链账户地址。
- [final-account-conflict.png](final-account-conflict.png)：重复地址返回 409，页面保留输入并显示请求编号。
- [result.json](result.json)：管理端 6 项检查，含 D06 两个版本原件逐字节一致、V2 核验可引用、旧 V1 核验/原件受限、学生差异接口 403、角色按钮与非法审核 403。
- [cross-role-result.json](cross-role-result.json)：同一服务上的发布 V1 → 审核 → 学生引用 V1 → V2 待审仍引用 V1 → 批准后只引用 V2 → 流式 Q06 → 旧引用失效不重放 → 历史会话与停用库阻止继续提问；对应 [v1-source.png](v1-source.png)、[v2-answer.png](v2-answer.png)。

脚本为 `scripts/m7-final-browser.mjs`，可按以下方式重跑（需先启动专用测试 PostgreSQL 与 fixture）：

```sh
python -m scripts.m6_live_fixture --port 18088
# 另一个终端
$env:VITE_API_TARGET='http://127.0.0.1:18088'
npm run dev:v1 -- --port 4180 --strictPort
# 第三个终端
$env:M7_WEB_URL='http://127.0.0.1:4180'
$env:M7_FIXTURE_STATE='runtime/m7-live-fixture.json'
$env:M7_EVIDENCE_DIR='runtime/m7-final-evidence'
node scripts/m7-final-browser.mjs
```

fixture 每启动一次创建新的临时 schema；重跑前先重启 fixture，避免文档标题重复影响定位。

## 统一 main 四节点 FISCO 验收

按 [4 号联调说明](../../../member4/integration.md) 在同一 `main@2bfcff4` 构建 `chain/registry/Dockerfile` 并运行独立 Compose 项目：

```powershell
./chain/registry/prepare.ps1
New-Item -ItemType Directory -Force -Path build | Out-Null
Copy-Item docs/deliverables/registry/Registry.abi build/contracts_Registry_sol_Registry.abi
Copy-Item docs/deliverables/registry/Registry.bin build/contracts_Registry_sol_Registry.bin
docker compose -p campus-m7-final -f compose.registry.yaml build air
docker compose -p campus-m7-final -f compose.registry.yaml up -d --wait --wait-timeout 180 air db
docker compose -p campus-m7-final -f compose.registry.yaml run --rm -T --no-deps runner
```

本轮结果（完整值见 [registry-summary.json](registry-summary.json) 与 [registry-full.json](registry-full.json)）：

- 合约：`0x6849f21d1e455e9f0712b1e99fa4fcd23758e8f1`
- 验收文档：`6793c81c6b354f62a8dcea0e191cbfde`
- 换版交易：区块 `#15`，交易 `0x5aab6535b7489d2f2e8a9a864b63ac7c1db642bf5cfcbad6f6f19cf4bfcb4940`，合约事件依次为 V1 已替换、V2 通过；node0 与 node2 独立回读一致。
- 版本状态：V1 登记/审批后为 `pending` → `active`；V2 登记后待审期间 Q05 仍引用 V1（10%），V2 审批后 Q05、V01、B04、Q06 结束事件均指向同一交易，引用变为 8%。
- 状态流：登记与审批写入后先为 `processing`，`run_once()` 确认后变为 `confirmed`；管理端对 `processing` / `failed` / `confirmed` 和 409 刷新行为由 24 项 Mock 浏览器回归覆盖。
- 完整性：仅改 V2 第 1 段后文件摘要仍通过，分块根和证明失败，Q05 拒答；证书目录不可用时核验、链查询和问答返回 503。
- 链与节点：4 个节点在线、每节点 3 个连接；B01 高度 20、交易数 20；归档中的 `registry-full.json` 含 V02 各段证明与完整事件列表。

## 实验接口复查

在统一 fixture 的 `/api/v1/experiments` 上使用管理员身份实测：默认 A/B、六场景、三轮得到 216 条样本、12 组统计，CSV 含表头共 217 行、27 列。请求含 `chain` 组时任务进入 `failed`，错误为“C 组真实联盟链尚未接入……”，导出返回 409；页面行为与 [experiments-examples.json](../../../../../docs/experiments-examples.json) 一致。结果摘要见 [experiments-summary.json](experiments-summary.json)。

## Docker 构建与自动化复查

在 `git worktree add --detach <临时目录> 2bfcff4` 的干净目录中执行：

```sh
docker build --target web --build-arg VITE_STUDENT_API=v1 -t campus-m7-final-web:2bfcff4 .
docker build --build-arg VITE_STUDENT_API=v1 -t campus-m7-final:2bfcff4 .
```

两次构建均通过；完整镜像 ID 为 `sha256:667358fd143d76c043887a90b54fd085b8c1cadbff5bc250ea185a80a51df53e`，`web` 阶段镜像 ID 为 `sha256:2b476684ac118d5a27c5de2024a007369d634dfbe80f30442b12214a8ee1a376`。在同一工作目录确认：

```sh
npm run typecheck
npm test
npm run build
npm run test:e2e -- admin
```

## 仍然依赖外部环境的事项

- C 组真实链实验仍需 8 号实验服务接入后按相同配置复跑 A/B/C，并交 9 号复核；当前只验证 A/B 与 C 组失败路径，不把失败或模拟值计为 C 组结果。
- 团队共享链和在线生成模型仍需 2/3/4/5 号部署；本轮四节点为独立单机双机构环境，问答使用原文摘录，未调用外部模型。
- 浏览器跨角色流程在统一 `main` 的本地账本 HTTP 服务上复验；四节点 `chain.registry.acceptance` 在当前 `main` 上以 FastAPI TestClient 验证同一业务接口与真实回执，界面层四节点截图沿用 [P0 记录](../p0/README.md) 与 [P1 复验](../p1/README.md)。
