# 知源 · 基于联盟链的可信 RAG 知识库问答系统

知源是一个面向高校规章制度的课程原型。学生可以提问并核对引用条文，教务处、学生处和学院可以提交文件、审核新版、废止旧规。项目研究的问题是，**当同一份制度出现多个版本，或知识库里的文字被改动时，问答系统应该引用哪一版？**

例如，奖学金申请门槛从专业前 10% 调整到前 8%。新版待审时，系统仍引用旧规；审核通过后，系统切换到新规。如果新版片段与登记的摘要不一致，系统排除这一版。没有其他匹配的有效依据时，系统拒答。示例均为虚构的教学数据。

> **联调入口** 默认使用本地账本、关键词检索和原文摘录。参见 [4 号数据库、核验与问答联调](docs/deliverables/member4/integration.md)。[链查询](docs/2号链查询联调.md)、[独立四节点验收](docs/deliverables/registry/README.md)和[模型问答](docs/deliverables/member5/README.md)分别提供环境与验证说明。

[快速启动](#快速启动) · [复现换版与校验](#复现换版与校验) · [技术栈](#技术栈) · [前后端接口](#前后端接口) · [分工与排期](docs/分工与排期.md)

## 团队开发入口

3 号的 V01–V03 已支持本地联调。参见[合约、接口与验收说明](docs/3号联调与验收.md)、[三段固定样例](docs/registry-sample.json)和[本地响应](docs/verification-examples.json)。容器启动后运行 `docker compose exec -T app python -m tests.demo_verification` 可独立复现。FISCO 四节点验收使用独立 Compose 项目，团队共用环境仍需单独部署。

6 号与相关成员交接请先读[6 号成员对接清单](docs/6号成员对接清单.md)，并使用 [HTTP 联调模板](docs/接口联调.http) 和 [JSON 格式样例](docs/integration-examples.json)。**本版学生注册只填用户名、密码**，前后端与两个 OpenAPI 快照已同步；返回的 `User.display_name` 默认取用户名，管理员建号接口仍保留显示名。

**6 号学生端与公共框架已重做**：入口为 `frontend/src/main.ts`，包含学生五页与 7 号完整管理端。先看[前端协作约定](docs/前端协作约定.md)、[6 号交付说明](docs/6号交付说明.md)和[给 7 号的回复](docs/给7号的回复.md)。独立预览执行 `npm ci`、`npm run dev:mock`，或双击 `preview-student.cmd`。Mock 顶部常驻标识。默认生产构建适配当前 main 的 v0 业务；`npm run dev:v1` / `npm run build:v1` 接其他成员的 v1 后端。2026-12-20 已复核所有上传分支并完成真实本地模式联合验收，分支、证据与剩余模型/链部署要求见 [6 号联调复核](docs/6号联调复核与剩余工作.md)。


1 号负责的身份、机构、管理统计和审计接口已实现，见[身份联调与演示](docs/身份联调.md)。其余 v1 功能按[目标接口文档](docs/前后端接口文档.md)和 [v1 OpenAPI](docs/openapi-v1.json) 分工开发。原有 4 个操作均需登录。

|领取任务|开发文档|
|---|---|
|全员|[九人分工、交付时间和双人答辩](docs/分工与排期.md)、[接口认领和验收表](docs/接口任务表.csv)|
|1–5 号|[接口开发清单](docs/前后端接口文档.md)、[跨模块联调顺序](docs/联调约定.md)|
|6、7 号|[重做学生端与管理端的 15 个页面](docs/前端重做.md)|
|8、9 号|[实验目的与内容](docs/实验设计.md)、[36 个案例](experiments/cases.csv)、[结果模板](experiments/results-template.csv)|

## 快速启动

### 1. 准备环境

- Windows 使用 Docker Desktop 并切换到 Linux 容器。其他系统可使用 Docker Engine 和支持 `--wait` 的 Docker Compose。
- 首次构建需要能下载 Docker 镜像、npm 包和 Python 依赖。宿主机无需单独安装 Node.js、Python 或 PostgreSQL。
- 解压项目，在包含 `compose.yaml`、`Dockerfile` 和 `start.cmd` 的目录打开终端。以下命令都在这个目录执行。
- 默认使用本机端口 `8080`。复制 `.env.example` 为 `.env`（已有文件直接编辑）。学生可直接注册。首次设置 `INITIAL_ADMIN_PASSWORD` 创建 admin，发布员和审核员由管理员通过[账号与机构](http://127.0.0.1:8080/#/admin/users)建立。

### 2. 启动应用

Windows 可直接双击 [start.cmd](start.cmd)。使用终端时执行以下命令。

```sh
docker compose version
docker compose up -d --build --wait
docker compose ps
```

看到 `db` 和 `app` 均为 `healthy` 后，打开 [系统首页](http://127.0.0.1:8080/)。注册学生账号后，页面顶部应显示“本地模拟账本”。全新数据卷下文档列表为空，需上传并审核后才能查询。

| 地址 | 用途 |
| --- | --- |
| [http://127.0.0.1:8080/](http://127.0.0.1:8080/) | 提问、查看引用、管理和审核文档 |
| [交互式接口文档](http://127.0.0.1:8080/docs) | 在 Swagger UI 中试调接口，写操作会修改当前库 |
| [文档列表](http://127.0.0.1:8080/api/documents) | 需 Bearer 令牌，可在 Swagger 授权后检查 |
| [OpenAPI JSON](http://127.0.0.1:8080/openapi.json) | 获取运行中服务的接口定义 |

### 3. 停止与再次启动

双击 [stop.cmd](stop.cmd) 或执行 `docker compose down`。再次使用时运行 `docker compose up -d --wait`。修改代码或依赖后需重新执行带 `--build` 的启动命令。

**数据会跨重启保留。** PostgreSQL 使用命名卷 `campus-trace_pg_data`。避免执行 `docker compose down -v`，该命令会删除项目数据卷。首次启动时，空库会优先从旧 Docker 卷只读迁移 SQLite 数据；没有旧数据时加载 [示例制度](data/samples.json)。宿主机的 `runtime/campus.db` 不参与运行。详见 [数据库与备份说明](docs/数据库.md)。

## 复现换版与校验

### 手动演示

管理员可管理账号、机构和查看审计，文档管理仍为占位页。以下发布/审核操作目前需通过 Swagger 调用对应接口；管理端占位页没有上传或审核按钮。

请在独立测试库中按[身份联调说明](docs/身份联调.md)创建学生、学生处发布员和独立审核员。先用发布员新建《奖学金评审办法》，正文填写“校级奖学金申请条件包括学年成绩排名位于专业前 10%，且本学年无纪律处分。”，再用审核员批准。第 1 步使用学生账号，第 2 步使用发布员，第 4 步使用审核员。只想验证逻辑且不改变现有数据时，直接运行下一节的隔离实验。

| 步骤 | 在页面上操作 | 预期结果 |
| --- | --- | --- |
| 1. 查询现行制度 | 在“制度问答”点击“奖学金申请条件是什么？”，展开第一条引用 | 显示前 **10%**、学生处、V1 和校验结果 |
| 2. 提交修订 | 在“文档与审核”选择“更新 · 奖学金评审办法”，粘贴下方示例正文，提交审核 | V2 待审核，V1 仍生效 |
| 3. 复核待审行为 | 返回问答页，重新问同一问题 | 仍引用 V1，回答前 **10%** |
| 4. 批准修订 | 在管理页核对 V2 正文，点击“通过”并确认，再次提问 | 只引用 V2，回答前 **8%**，V1 显示“已替换” |

示例正文可直接复制。

```text
奖学金申请条件调整为学年成绩排名前 8%。
```

选择“新建文档”会产生独立的文档 ID。演示换版时，请务必从下拉框选择原文件。系统也支持上传不超过 2 MiB 的 UTF-8 TXT、Markdown 或文字型 PDF，扫描件暂不支持 OCR。

### 自动测试和对照实验

保持两个容器运行，执行以下命令。测试和实验分别创建临时 PostgreSQL schema，结束后自动清理，不修改演示库。

```sh
docker compose exec -T app python -m unittest discover -s tests -v
docker compose exec -T app python -m experiments.smoke
```

- 第一条命令运行回归测试，覆盖身份权限、日志和统计、排序与拒答、版本切换、驳回、文件与片段及元数据校验、并发提交和事务回滚。预期末尾显示 `OK`。
- 第二条命令对比开启和关闭校验时的候选片段。最后一组将新版片段改为前 90%。关闭校验时能看到异常文字，开启校验时返回空列表 `[]`。实验只衡量这组样例的候选过滤行为，未测量模型准确率或联盟链性能。

## 技术栈

| 层次 | 当前实现 | 负责的工作 |
| --- | --- | --- |
| 前端 | Vue 3、Vite 7、TypeScript、Pinia、Vue Router、Element Plus | 学生五页、来源核验、公共框架；管理概览、账号与机构、审计日志 |
| 后端 | Python 3.13、FastAPI、Pydantic、Uvicorn | JSON API、参数与响应校验、静态网页托管 |
| 数据库 | PostgreSQL 17、Psycopg 3 | 存储原文、分块、版本和审核记录，通过事务和唯一索引约束版本状态 |
| 解析与检索 | pypdf、defusedxml、pgvector | TXT、MD、文字 PDF、DOCX 按行分块，每段最多 400 字符。v1 可融合中文向量和关键词，默认最多 3 段 |
| 完整性校验 | SHA-256、Merkle 树 | 比对原文件摘要、全部片段重算的根哈希和发布信息摘要 |
| 回答生成 | 默认原文摘录，可选 HTTPX 调用外部模型 | 用通过校验的片段组织回答并展示来源 |
| 登记合约 | Solidity 0.6.12、FISCO BCOS Air | 在独立四节点环境验证发布、审核、换版与废止 |
| 构建与部署 | Docker Compose、Node.js 24 多阶段构建 | 构建前端并复制到 Python 镜像，启动应用和数据库两个服务 |

### 请求如何流转

```text
浏览器 → 127.0.0.1:8080 → app（FastAPI，容器内 8000）→ db（PostgreSQL，内网 5432）
                           ├─ 托管 Vue 构建产物
                           ├─ 文档提交 → 解析分块 → 登记摘要 → 等待审核
                           └─ 用户提问 → 校验版本与摘要 → 检索片段 → 摘录或生成 → 附带引用
```

RAG 指检索增强生成。v0 保留原双字符检索。v1 通过 `POST /api/v1/ask` 限定知识库，每轮重新核验有效版本。配置 `EMBEDDING_BASE_URL` 后启用 pgvector，未配置则使用关键词。配置生成服务后只向它提供通过核验的条文。无有效依据时拒答。参见[问答、索引与实验复现](docs/deliverables/member5/README.md)。

**可信范围**　模拟账本和文档存放在同一数据库，后端按登录账号检查权限。校验通过表示内容与登记记录一致，不能证明政策本身正确、模型回答准确或多个机构已达成共识。请仅在本机演示。合约编译和链上部署是独立步骤，Docker 启动不会创建链节点。

## 前后端接口

学生注册、登录、身份恢复、退出和机构选择使用 `/api/v1`。以下是保留的 4 个业务操作。新建与换版共用提交接口，三种审核动作共用审核接口，列表和问答直接返回校验信息。

| 方法与路径 | 前端功能 | 关键参数与结果 |
| --- | --- | --- |
| `GET /api/documents` | 页面初始化、文档列表、版本历史、预览与校验 | 返回 `ledger` 和有权查看的版本 `items`，含正文预览及摘要 |
| `POST /api/documents` | 新建文档或提交新版本 | 传标题、部门和 Base64 正文；换版附原 `id`，返回 `id`、`v` |
| `POST /api/documents/{key}/{v}/review` | 通过、驳回、废止 | `key` 取文档 ID，`action` 取 `active`、`rejected` 或 `revoked` |
| `POST /api/ask` | 提问、查看引用或拒答原因 | 传 `question`，返回 `mode`、`answer`、`sources` |

管理接口和 B01–B04 均可在 Swagger 中使用。链查询默认关闭，返回 503 和 `CHAIN_DISABLED`。页面上的“校验通过”来自响应中的 `valid` 字段。只有 `valid=true` 且 `status=active` 的版本能参与检索。

[运行接口快照](docs/openapi.json) · [15 组请求响应样例](docs/examples.json) · [双机构回读与四阶段故障实测](docs/deliverables/chain/README.md)

## 可选配置

需要修改端口或接入模型时，将 [.env.example](.env.example) 复制到项目根目录并命名为 `.env`，已有文件直接编辑。保存后执行 `docker compose up -d --wait`。

| 变量 | 用途 |
| --- | --- |
| `INITIAL_ADMIN_PASSWORD` | 首次创建 admin 使用，创建后可清空，不覆盖已有密码 |
| `APP_PORT` | 默认 8080。端口被占用时改为 18081，并在访问地址中同步替换端口 |
| `POSTGRES_PASSWORD` | 默认值仅供本机演示。已有数据卷改密需同步更新数据库角色密码 |
| `LEDGER_MODE` | 默认镜像使用 `local`。使用 `fisco` 时需专用镜像、独立数据库、证书和已授权合约，见[联调说明](docs/deliverables/member4/integration.md) |
| `EMBEDDING_BASE_URL` | 留空使用关键词检索。启用时需匹配模型、版本、维度和 pgvector，见[向量迁移](docs/数据库.md) |
| `LLM_BASE_URL` | 模型接口基础地址，按服务要求包含版本路径，程序自动追加 `/chat/completions` |
| `LLM_MODEL` | 模型服务提供的模型名称 |
| `LLM_API_KEY` | 留空使用原文摘录。启用生成需同时填写以上三项模型配置 |

启用模型后，问题与命中片段会发送到指定服务。仅使用可对外提供的材料，不要分享 `.env`。出现 HTTP 502 时先检查三项模型配置，清空密钥并重新创建应用容器可恢复摘录模式。

## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 无法连接 Docker | 启动 Docker Desktop，确认 Linux 容器模式，运行 `docker info` |
| 构建时依赖下载失败 | 检查 Docker Hub、npm 和 PyPI 网络访问，再运行带 `--build` 的启动命令 |
| 页面打不开或启动等待超时 | 执行 `docker compose ps -a` 和 `docker compose logs --tail 80 db app`，检查端口和数据库连接 |
| 重启后示例仍然是旧数据 | 命名卷会保留历史。用隔离实验复现初始样例，勿直接删除数据卷 |
| 修改前端后页面没有更新 | 重新执行 `docker compose up -d --build --wait`，再刷新页面 |

## 代码与协作

### PR 自动检查

[PR checks](.github/workflows/pr-checks.yml) 在 PR 创建、重新打开或更新提交时并行运行三项检查。同一 PR 有新提交时会取消旧任务。

| 检查名称 | 验证内容 |
| --- | --- |
| Frontend and contracts | Node.js 24 按锁文件安装依赖，运行 TypeScript 和前端单元测试，构建 Vue、编译 Solidity，确认首页、ABI 和字节码均非空 |
| Student frontend browser tests | Chromium 验证学生端正常、拒答、断链、历史换版、注册权限与手机布局；在显式 Mock 模式下验证界面 |
| Docker and PostgreSQL tests | 构建并启动容器，检查首页与 OpenAPI，运行全部后端测试、版本校验实验和接口样例 |

检查使用独立的 PostgreSQL、模拟账本和离线摘录，无需模型密钥。需要阻止检查失败的 PR 合并时，在 GitHub 的目标分支规则中将上面三项设为必需状态检查。

| 路径 | 内容 |
| --- | --- |
| [frontend/](frontend/) | 问答页、审核页、样式与前端构建配置 |
| [backend/main.py](backend/main.py) · [schemas.py](backend/schemas.py) | 路由、业务流程和响应结构 |
| [backend/database.py](backend/database.py) · [ledger.py](backend/ledger.py) | 建表、迁移、模拟账本与版本管理 |
| [backend/knowledge.py](backend/knowledge.py) · [rag.py](backend/rag.py) | 分块、摘要、检索与回答 |
| [contracts/Registry.sol](contracts/Registry.sol) | 合约源码。单独编译需 Node.js 24，在根目录执行 `npm ci` 和 `npm run contract`，产物在 `build/` |
| [tests/](tests/) · [experiments/](experiments/) | 回归测试、接口示例导出与对照实验 |
| [compose.yaml](compose.yaml) · [Dockerfile](Dockerfile) | 容器编排与镜像构建 |

团队协作请参阅 [九人分工与十天排期](docs/分工与排期.md)、[链适配与实验约定](docs/联调约定.md) 和 [数据库说明](docs/数据库.md)。
