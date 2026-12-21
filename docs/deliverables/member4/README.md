# 4 号 · 知识库与文档工作流交付

K01–05、D01–08 已在 local 和本机 FISCO 四节点验收，保留身份管理、链查询、核验、问答与实验路由。[联调与交接](integration.md)列出复现命令、证据和各成员接入事项。实际路由见[运行接口快照](../../openapi.json)，目标接口见 [v1 定义](../../openapi-v1.json) 和 [团队约定](../../前后端接口文档.md)。

- 阶段一已接入 K01–04。启动时自动迁移，按机构创建历史库。管理员可查全校，管理写入限本机构，发布员和审核员只查本机构。学生按有效可验证文档计数。改名、停用和重启保留原关联。

- 阶段二已接入 D01–05。首版和换版以 multipart 提交，保存原件和文件名。历史记录缺失 author_id 时返回空字符串，前端按历史署名缺失处理。DOCX 读取正文 XML 段落，图片和扫描件不做 OCR。新版待审时仍保留 V1。

- 阶段三已接入 D08。审核意见和审核人仅供授权管理角色查看。批准时复算三项摘要，冲突和校验失败返回 409。

- 阶段四已接入操作日志与回执校验，详见[链适配交接](ledger.md)。阶段七补充实际签名、队列轮询、只读复核和节点重启验收。

- 阶段五已接入 K05、D06、D07。下载保留原始字节，历史文件缺失名称时使用 document-v版本号 和推断的扩展名。TXT、MD 按行比较，PDF、DOCX 按入库段落比较。

## 合并和复现

原系列中仅 #10 直接合入 main。#11–15 分别合入前一阶段的功能分支，因此 `main@e41d0b9` 只有 K01–04。此次将第六阶段的完整代码树 `c77613e` 合回集成分支，保留原提交历史。合入 main 后无需重新合并下表的旧 PR。建议保留提交历史，方便后续合入基于 `ca5b20d` 开发的 3、5 号分支。

|顺序|内容|验证入口|
|---|---|---|
|[#10](https://github.com/huangmaojun666/campus-trace/pull/10)|迁移、权限、知识库|test_document_migration、test_catalog|
|[#11](https://github.com/huangmaojun666/campus-trace/pull/11)|上传、查询、换版|test_documents|
|[#12](https://github.com/huangmaojun666/campus-trace/pull/12)|审核、废止|test_reviews|
|[#13](https://github.com/huangmaojun666/campus-trace/pull/13)|回执与对账|test_ledger_sync，测试网关|
|[#14](https://github.com/huangmaojun666/campus-trace/pull/14)|空库、下载、版本对比|test_extras|
|[#15](https://github.com/huangmaojun666/campus-trace/pull/15)|四角色组合验收、迁移说明|test_member4_flow、文本和空白 PDF 测试|
|[#21](https://github.com/huangmaojun666/campus-trace/pull/21)|补齐主分支缺失的第 2–6 阶段，保留 2、8 号路由|test_member4_flow|
|阶段七|接入 3、5 号分支，补齐用户、账本、会话、向量迁移与问答实时核验|test_member4_integration、chain.registry.acceptance|

从仓库根目录构建，使用独立测试环境和 local 模式。跨角色测试会在临时 schema 创建身份、建库、上传、审核和换版，覆盖全部 13 个 K/D 操作。以下命令执行本地回归。四节点交易与 Q05、Q06 的组合测试使用[独立验收入口](integration.md)。

```sh
docker compose up -d --build --wait
docker compose exec -T app python -m unittest tests.test_member4_flow -v
docker compose exec -T app python -m unittest discover -s tests -v
docker compose exec -T app python -m experiments.smoke
```

## 团队原排期

|时间|接口与工作|验收方式|
|---|---|---|
|12/17 D3|先迁移旧文档归属，接入 K01–04。复用 auth 的 current_user、require_org、pagination、paginate 和 audit|7 号按机构建库、筛选、改名和启停。6 号只能选择启用库。停用后旧问答入口也不得检索该库|
|12/18 D4|D02 首版 → D01/D04/D05 查待审 → D08 独立审核 → D03 换版 → D08 批准|同一 doc_id 演示 10% → 待审仍为 10% → 8%。查库文档数始终按可见文档去重|
|12/19–20|跑并发、授权、回执失败和迁移回归，整理 P0 证据|带上成功和异常用例更新[任务表](../../接口任务表.csv)。真实链未接通时标明 local|
|P0 通过后至 12/22|K05 删空库、D06 下载、D07 差异，交迁移说明和测试记录|非空删除 409，文件字节与名称不变，样例仅第一段变化|

## 数据关系与升级

现有表为 orgs、users、docs、registry。新增表为 knowledge_bases、documents、reviews、ledger_operations。保留 docs 作为版本表，避免改动既有摘要和检索入口。

```mermaid
erDiagram
    orgs ||--o{ users : employs
    orgs ||--o{ knowledge_bases : owns
    knowledge_bases ||--o{ documents : contains
    documents ||--|{ docs : versions
    users o|--o{ docs : submits
    docs ||--o| registry : registers
    docs ||--o{ reviews : decisions
    users ||--o{ reviews : reviews
    docs ||--o{ ledger_operations : receipts
    registry ||--o{ version_events : changes
    docs ||--o{ chunk_vectors : indexes
    users ||--o{ chats : owns
    chats ||--o{ chat_turns : contains
    knowledge_bases {
        text id PK
        text org_id FK
        text name
        text category
        boolean enabled
    }
    documents {
        text id PK
        text kb_id FK
        text org_id FK
    }
    docs {
        text id PK,FK
        int v PK
        text author_id FK
        text filename
        text media_type
        bytea raw
        text chunks
    }
    ledger_operations {
        text id PK
        text doc_id FK
        int v FK
        text action
        text sync
        text tx_hash
        bigint block_number
        text contract_address
        jsonb events
    }
```

1. 升级前备份，记录文档数、版本数、状态与摘要。沿用 [初始化事务锁](../../../backend/database.py)，旧 SQLite 导入及 initialize_identity 完成后，按 org_id 将无归属文档放入各机构独立的历史库。以原 id 建文档，不按标题合并。多次启动不重复建库。若同一 id 跨机构，回滚并列出冲突。
2. 用复合外键约束库、文档、版本机构一致。对外 doc_id 等于 docs.id，版本主键沿用 (id,v)。保留 one_pending、one_active 两个部分唯一索引。升级后比对原始字节、分块、署名、时间及三项登记值，禁止根据现存原文重算并覆盖历史摘要。
3. 新文件保存原名、类型与原始字节。旧记录可能没有文件名或 author_id，保留历史署名。v1 以空字符串表示缺失的 author_id，避免将旧作者绑定到同名新账号。
4. 旧 /api/documents 写入口也要维护归属和启停限制。学生列表、正文、下载和 /api/ask 共用可见性检查，避免只隐藏前端菜单。对停用机构或库、未批准、未确认、校验失败的内容不提供学生访问。

## 换版、审核和回执

- D03 在事务内锁定文档行，比较 base_v 与当前最大版本号，检查待审和未决操作。并发两次换版仅一次成功，另一请求返回 409。驳回后也按最新提交号递增。学生的 latest_v 只反映可见版本。
- D08 只允许授权机构的独立审核员。approve、reject 要求 pending，revoke 要求 active。批准在同一事务内将旧版置 expired，再启用新版。驳回保留旧版，废止不回退。reviews 保留操作者、时间和意见，ledger_operations 另存操作 ID。
- local 继续使用 LocalLedger，confirmed 仅表示本地提交。真实链建议先持久化 processing 操作，事务外发交易，核对回执、Changed 事件、records、owner 和 active 后再事务更新业务状态。一次批准可能包含旧版失效和新版生效两个事件。
- 交易超时时按操作 ID、交易哈希和 (doc_id,v) 回读对账，禁止盲目重发。明确失败记 failed，禁止生效。链不可用返回 503，不切回 local。7 号按 D04 每 2 秒轮询，30 秒后停止并提示刷新。

## 交接项

|成员|需对齐的事项|
|---|---|
|1 号|已在 main.py 注册路由，复用身份、错误与审计。重新构建以安装 python-multipart、defusedxml。请核对历史作者字段和管理员写入边界|
|2、3 号|提供回执样例、签名账户映射、登记和审核后的回读接口。[合约](../../../contracts/Registry.sol) 要求换版账户等于首次 owner。同机构不同发布员可能触发 wrong publisher，需先约定机构签名或限定原账户，并检查审核账户独立|
|5 号|确认 TXT、MD、PDF、DOCX 解析入口、分段顺序、向量维度与重建方式。分段变化会改变 Merkle 根，旧版不可静默重分块|
|6 号|K01/K03/D01/D05 和 P1 D06。联调时关闭 Mock，设置 VITE_STUDENT_API=v1。使用真实返回的 ID，禁止把样例 d1 写死|
|7 号|对照[管理端清单](../admin/documents.md)。D01 每文档一行，D04 按版本分页。首版和换版字段见下方请求文件|
|8、9 号|8 号可用 isolated(with_samples=False) 获取空文档测试空间，默认仍加载三份样例。9 号可使用上方设计图，真实链证据须待实际交易后补充|

## 可复现材料

在仓库根目录、已启动的测试环境运行以下命令。新增测试直接调用旧库导入函数，在临时 PostgreSQL schema 验证重复初始化、三版历史和被改动原文的摘要不被覆盖。该测试不覆盖 Docker 旧卷自动挂载。

```sh
docker compose exec -T app python -m unittest tests.test_document_migration tests.test_flow -v
docker compose exec -T app python -m experiments.smoke
```

[首版](award-v1.txt) 和 [新版](award-v2.txt) 均为教学样例，已通过 v1 上传、审核、查询和 v0 问答验证。固定标题为“校级奖学金评审办法”，机构为“学生处”，署名为 publisher，使用仓库原始 LF 字节。改署名后元数据摘要随之变化。

|校验项|结果|
|---|---|
|V1 文件 SHA-256|`298ca466d9ad51854d3c8e32db630bf97282defe1e249a615000ac24939dafc7`|
|V1 Merkle 根|`44c5b071a09719f5abd758f4a186fad2b2e95d46663b75df7449efc11c9d7c3a`|
|V2 文件 SHA-256|`045626618bd4a98ec4701dea98ece0cb0c911be73b286f27ced662f6d17b51e9`|
|V2 Merkle 根|`dcc0db66dc05f1e9de3aba08853cb1a3049191c1285f5d558292e50d3388b667`|
|两版元数据摘要|`7687a419fc22ab82cd26629c244ab52159619cb34c1c7031d3d09aed0482eb40`|

在 VS Code REST Client 中按顺序执行 [workflow.http](workflow.http)。仅连接隔离测试库。将四个角色的短期令牌放入文件开头列出的本机环境变量，发布员、审核员、管理员使用 student-office 的独立账号。K02 和 D02 响应会提供后续请求的 ID。学生端分页返回示例如下，示例 ID 仅用于说明字段。

```json
{"items":[{"id":"d1","kb_id":"k1","title":"校级奖学金评审办法","org_id":"student-office","latest_v":1,"active_v":1}],"page":1,"size":20,"total":1}
```

V2 待审时，管理端同一行应显示 latest_v=2、active_v=1。旧版重复换版当前返回 400，v1 返回 409。另测未登录 401、跨机构写入或自审 403、学生越权查正文 404、超 2 MiB 413、不支持类型 415、空文件 422。
