# 7 号管理端第一阶段验收

## 演示步骤

1. 按[项目说明](../../../README.md)启动独立测试环境，首次设置 INITIAL_ADMIN_PASSWORD，用 admin 登录。打开 [管理概览](http://127.0.0.1:8080/#/admin/overview)，切换 7、14、30 天。文档和片段为当前总量，其余指标按时段统计，趋势按后端 UTC 日界线分组。
2. 打开 [账号与机构](http://127.0.0.1:8080/#/admin/users)，在机构管理中新建测试学院。在账号管理中新建发布员并绑定该机构，按角色查询，再编辑为审核员，停用并启用账号。当前管理员的编辑、停用和本机构的停用按钮不可用。
3. 停用再启用测试学院。停用会清除该机构所有会话，编辑账号也会清除该账号的会话。只在独立环境演示。
4. 打开 [审计日志](http://127.0.0.1:8080/#/admin/audit-logs)，选择 admin，起止日期都填当天，粘贴机构 ID 作为目标。应有创建、停用、启用三条记录，逐条核对结果和请求编号。结束日包含全天，按 UTC+8 次日零时排除上界。
5. 故障演示运行 `npm run dev:mock`，用 admin 和任意非空密码登录。顶部切换到断链，统计保留，节点区域提供请求编号与重试。切到服务失败，再切回正常。Mock 数据仅在当前页面生命周期内有效。

## 接口接通表

以下路径均带 `/api/v1` 前缀。真实联调使用本地 FastAPI 和隔离 PostgreSQL，测试账号及机构均为临时数据。

| 接口 | 结果 |
| --- | --- |
| POST /auth/login、GET /auth/me | 复用共享登录态，登录已实测，身份恢复有 Mock 回归 |
| GET /dashboard | 已接通，空库返回零值 |
| GET、POST /users，PATCH /users/{id} | 已实测列表、新建、绑定、改角色、启停 |
| GET、POST /orgs，PATCH /orgs/{id} | 已实测列表、新建、启停 |
| GET /audit-logs | 已实测操作人、时间段、目标组合筛选 |
| GET /chain/nodes | 当前后端返回 404，概览显示未提供接口，Mock 可看节点状态 |
| GET /chain/transactions/{tx_hash} | 仅按契约提供 TxDetail，真实回执待联调。本地模式不请求回执 |

## 验收材料

- 真实接口截图包括[概览](overview.png)、[账号](users.png)、[机构](orgs.png)、[审计](audit.png)和[手机概览](mobile.png)。顶部 v0 指学生业务适配，管理接口使用 v1。
- [Mock 概览和节点](overview-mock.png)及[断链、失败与恢复录屏](failure-mock.webm)均使用模拟数据。
- 自动化验证使用 `npm run typecheck`、`npm test`、`npm run build` 和 `npm run test:e2e`。

## 未完成项

第 4–10 页留待后续阶段。与 4、8 号对接业务和实验接口、与 6 号验证 V2 待审仍引用 V1 及批准后切换、真实链节点与交易回执均未完成。VersionBadge 和 TxDetail 在后续业务页面接入。
