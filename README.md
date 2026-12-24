# 知源 · 基于联盟链的可信 RAG 知识库问答系统

[项目介绍](#项目介绍) · [核心特性](#核心特性) · [技术栈](#技术栈) · [快速开始](#快速开始) · [使用说明](#使用说明) · [对照实验](#对照实验)

## 项目介绍

知源是一个面向高校规章制度的检索增强生成（RAG）问答原型。学生可以从回答追溯到具体条文、文件版本和审批记录。教务处、学生处及学院可以分别管理知识库，由发布员提交制度，审核员决定是否生效。

**同一个问题，制度换版后应该怎么答？** 以仓库中的虚构奖学金办法为例，学生提问“奖学金申请成绩排名上限是多少？”。系统会根据审批状态和校验结果选择依据。

| 制度状态 | 预期回答 | 依据 |
| --- | --- | --- |
| 首版已生效，新版待审 | 专业前 10% | [首版条文](docs/deliverables/member4/award-v1.txt) |
| 新版审核通过并确认生效 | 专业前 8% | [新版条文](docs/deliverables/member4/award-v2.txt) |
| 新版内容校验失败，且没有其他有效依据 | 拒答 | 排除异常片段，旧版仍保持失效 |

## 核心特性

- **制度版本管理**。支持 TXT、Markdown、PDF 和 DOCX 上传，保留原件、版本差异及审核时间线。发布和审核由不同账号完成。
- **引用可核验**。原文保存在数据库中，联盟链记录文件摘要、分块 Merkle 根、元数据摘要及版本状态。用户可核对引用片段、证明路径和审批交易。
- **有依据的问答**。支持关键词检索或关键词与向量混合检索。系统校验候选条文后再摘录或生成回答，证据不足时拒答。学生可查看历史会话和来源。
- **多机构协作**。管理员可维护机构与账号、查看审计日志。真实链模式提供节点、区块和交易查询，断链时报告错误，避免悄悄切换到模拟账本。
- **可复现实验**。同一套题库比较普通 RAG、中心化校验和联盟链校验，保留逐题结果、错误记录和耗时。

> 链上存证能帮助核对文件是否与登记内容一致、哪个版本已获批准。原始制度是否正确，仍由发布和审核机构负责。

## 技术栈

| 层级 | 主要组件 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Pinia、Vue Router、Element Plus |
| 后端 | Python、FastAPI、Pydantic、Uvicorn、Psycopg |
| 数据与检索 | PostgreSQL 17、pgvector、BGE-small-zh-v1.5（512 维） |
| 问答判定 | Qwen3-Reranker-0.6B、Qwen2.5-0.5B-Instruct、PyTorch、Transformers，支持 OpenAI 兼容接口 |
| 联盟链 | FISCO BCOS Air 3.17.0、Solidity 0.6.12、[Registry 合约](contracts/Registry.sol) |
| 部署与测试 | Docker Compose、unittest、Playwright |

## 快速开始

克隆仓库后，在项目根目录执行启动命令。Windows 用户请先启动 Docker Desktop 并选择 Linux 容器。首次构建需要联网下载镜像和依赖。

```sh
git clone https://github.com/huangmaojun666/campus-trace.git
cd campus-trace
```

### Windows 完整版（推荐）

使用 Docker Desktop（Linux 容器、x86-64）、Docker Compose 2.17+ 和 Node.js 24（含 npm）。先运行 `docker info`、`docker compose version` 和 `npm -v` 确认环境可用。

1. 双击 [start-full.cmd](start-full.cmd)。首次启动会编译前端与合约、构建镜像，并下载和校验链组件及约 2.3 GB 的模型权重。模型默认用 CPU 推理，无需外部 API 密钥。
2. 等待数据库、四节点链、模型服务和应用全部通过健康检查。浏览器会自动打开 [知源首页](http://127.0.0.1:18089/)，也可访问 [Swagger 接口文档](http://127.0.0.1:18089/docs)。
3. 在项目目录打开 `runtime/full/accounts.json`，按用户名查找本机随机生成的初始密码。首次启动的知识库为空，按下方[使用说明](#使用说明)导入示例。
4. 双击 [stop-full.cmd](stop-full.cmd) 停止。再次启动时会沿用原有账号、数据库、合约和链记录。

| 用户名 | 角色 | 主要操作 |
| --- | --- | --- |
| `publisher` | 发布员 | 创建知识库、上传首版、提交新版 |
| `reviewer` | 审核员 | 比较版本、批准、驳回、废止 |
| `student` | 学生 | 选库提问、查看原文、核对审批交易 |
| `admin` | 管理员 | 管理机构与账号、查看链节点和审计日志 |

**部署范围**　完整版在一台电脑上运行两个机构的四个真实 FISCO BCOS 节点。网页仅绑定本机，模型服务在容器内运行。此配置用于教学演示。请勿分享 `runtime/full/accounts.json` 或打包整个 `runtime/` 目录。

<details>
<summary>查看运行状态、排查启动失败或更新代码</summary>

在项目根目录打开 PowerShell，按需执行以下命令。

```powershell
# 查看各服务的健康状态
powershell -NoProfile -ExecutionPolicy Bypass -File .\full.ps1 status
# 查看最近的容器日志
powershell -NoProfile -ExecutionPolicy Bypass -File .\full.ps1 logs
# 更新前后端代码后重新构建并启动
powershell -NoProfile -ExecutionPolicy Bypass -File .\full.ps1 build
```

首次下载中断时，检查 GitHub、ModelScope、Docker 镜像仓库及软件包源是否可访问。已有部署会核对合约编译产物，修改合约前应备份数据库和节点卷并规划迁移。详见[启动脚本](full.ps1)、[容器配置](compose.full.yaml)和[四节点验收指南](docs/deliverables/registry/README.md)。

</details>

### 轻量开发模式（可选）

适合先体验文档审批和问答。安装 Docker 与支持 `--wait` 的 Docker Compose 即可，前后端和数据库均在容器中运行。

1. 将 [.env.example](.env.example) 复制为根目录下的 `.env`。已有配置时直接编辑，保留原文件。
2. 将 `INITIAL_ADMIN_PASSWORD` 设为自选的管理员初始密码。首次建库前也可设置 `POSTGRES_PASSWORD`。保留 `LEDGER_MODE=local`，模型地址及密钥留空。
3. 执行以下命令。

```sh
docker compose up -d --build --wait
docker compose ps
```

当 `app` 和 `db` 都显示 `healthy` 后，打开 [系统首页](http://127.0.0.1:8080/) 或 [Swagger 接口文档](http://127.0.0.1:8080/docs)。轻量开发模式使用**本地模拟账本、关键词检索和原文摘录**。

用 `admin` 登录，在“账号与机构”中为学生处分别创建发布员和审核员账号。学生可在登录页自行注册。初始密码变量仅在创建管理员时生效，修改它不会重置已有账号。

运行 `docker compose down` 停止服务。再次启动可执行 `docker compose up -d --wait`。数据保存在 Docker 卷中，请勿在需要保留数据时使用 `down -v`。

## 使用说明

### 用两份文件验证换版

首次使用空库时，请先发布一份制度。下面每一步都可以通过切换账号完成。

| 步骤 | 操作 | 检查结果 |
| --- | --- | --- |
| 1 · 发布员 | 在学生处新建“奖学金”知识库，上传 [award-v1.txt](docs/deliverables/member4/award-v1.txt)，标题填写“校级奖学金评审办法” | 首版进入待审列表 |
| 2 · 审核员 | 查看原文并批准首版，等待同步确认 | V1 生效 |
| 3 · 学生 | 选择“奖学金”库，提问“奖学金申请成绩排名上限是多少？” | 回答引用 V1，条文为前 10% |
| 4 · 发布员 | 在**同一文档**下提交 [award-v2.txt](docs/deliverables/member4/award-v2.txt) 作为新版 | V2 待审期间，再次提问仍引用 V1 |
| 5 · 审核员 | 对比两版差异，批准 V2 并等待同步确认 | V2 生效，V1 被替换 |
| 6 · 学生 | 重新提问，打开回答旁的引用来源 | 条文变为前 8%，可核对版本和片段证明。真实链模式下还可查看审批交易 |

再问一个库中没有依据的问题，例如“毕业典礼在哪个场馆举行？”。如果库中只有上述两份文件，系统应拒答且不附带旧引用。

### 在开发环境中接入自己的模型服务

完整版已内置本地模型，以下设置仅适用于 `compose.yaml` 启动的轻量开发环境。可在 `.env` 中单独配置生成和嵌入服务。保存后运行 `docker compose up -d --wait` 使配置生效。

| 配置项 | 用途 |
| --- | --- |
| `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` | 填写兼容服务的基础地址、模型名和密钥。后端会追加 `/chat/completions`，密钥留空时使用原文摘录 |
| `EMBEDDING_BASE_URL`、`EMBEDDING_MODEL`、`EMBEDDING_DIM`、`EMBEDDING_REVISION` | 启用混合检索，维度和版本须与实际权重一致。需要鉴权时填写 `EMBEDDING_API_KEY` |
| `APP_PORT` | 修改默认网页端口，默认值为 `8080` |

容器内的 `127.0.0.1` 指向容器自身。请使用后端可访问的模型地址。外部服务会收到问题或文档片段，请先确认材料可以提供给该服务。不要提交 `.env`、账号密码或链私钥。

### 验证运行状态

登录后查看页面顶部的账本、检索和模型配置。配置完整只表示服务地址等变量已填写。要确认某次回答是否真正调用了模型，请查看回答标识或 `POST /api/v1/ask` 返回的 `mode` 字段。

| 返回值 | 含义 |
| --- | --- |
| `generated` | 模型根据校验后的来源生成了回答 |
| `extract` | 展示已核验原文，完整版由模型选取依据 |
| `refused` | 当前没有足够的有效依据 |

完整版（18089）用混合检索召回候选，关键词只参与排序和追问补全。系统检查授权、版本和原文完整性后，将问题和候选原句交给 Qwen3-Reranker-0.6B。Qwen2.5-0.5B-Instruct 再判断最佳原句是否完整回答了问题。通过时后端按原文展示并绑定引用，返回 `extract`。相关但缺少答案时返回 `refused`，引用列表为空。模型判断可能有误，特别是需要合并多条证据的问题，当前会倾向于拒答。

完整版设置 `QA_ADAPTIVE=1`，模型配置缺失、超时或返回格式错误时只提示无法核实。系统不会改用候选段落作答。轻量开发环境（8080）不配置模型时仍提供离线规则摘录。配置兼容模型时，由模型返回直接回答问题的原句编号，后端校验编号并引用。

首次提问传入 `start_chat: true` 可以在保存首轮回答时一并创建会话。后续问题使用返回的 `chat_id`。流式接口接收 `progress: true` 后，在检索完成时发送 `progress` 事件，正文完成核验后再分段返回。管理概览中的问答结果指标仅统计升级后有结果记录的请求，历史校验次数继续保留。

发布员可先预览解析正文和重复文件提示。上传新版后，审核员在确认窗口核对生效影响。演示换版时可按上文步骤对照审核前后的答案，避免将教学示例与真实制度混用。

遇到生成失败时，先检查模型地址、密钥和模型名称。遇到核验不可用时，检查链节点、证书与合约配置。更多说明见[模型与向量索引](docs/deliverables/member5/README.md)、[链查询联调](docs/2号链查询联调.md)和[数据库备份](docs/数据库.md)。

## 对照实验

[正式实验](experiments/formal/evidence-chain/README.md)覆盖正常问答、文件篡改、片段篡改、版本替换、新版待审和无依据提问六种场景。36 道题在三个组中各运行三轮，共 324 条记录。

| 实验组 | 正确 | 回答错误 | 模型运行失败 |
| --- | ---: | ---: | ---: |
| A · 普通 RAG | 36 | 36 | 36 |
| B · 中心化校验 | 108 | 0 | 0 |
| C · 联盟链校验 | 108 | 0 | 0 |

A 组的 36 次模型失败集中在版本替换和新版待审场景。B、C 两组在这套教学题库中正确数相同。C 组还提供跨节点回读和审批交易证据，在正常场景的 18 对配对样本中，平均耗时比 B 组增加约 135 毫秒。

[实验设计](docs/实验设计.md) · [逐题结果](experiments/formal/evidence-chain/results.csv) · [模型与运行配置](experiments/formal/evidence-chain/run-metadata.md)

## 开发与协作

- [前端](frontend/src/)与[后端](backend/)通过 [v1 接口](docs/前后端接口文档.md)交互，可结合 [OpenAPI 快照](docs/openapi.json)和[联调请求](docs/接口联调.http)查看参数。
- [链节点与部署工具](chain/)和[智能合约](contracts/)负责链上登记、授权及回读。部署步骤见[四节点验收指南](docs/deliverables/registry/README.md)。
- [回归测试](tests/)与[持续集成配置](.github/workflows/pr-checks.yml)覆盖前端、合约构建和后端测试。参与开发前可查阅[任务分工](docs/分工与排期.md)与[联调约定](docs/联调约定.md)。

### 回归检查

前端只使用 `/api/v1`。启动完整版后从项目根目录执行 `npm run typecheck`、`npm test`，安装 Playwright Chromium 后运行 `npm run test:e2e`。浏览器测试读取本机 `runtime/full/accounts.json`，只向回环地址发送登录、退出和读取请求。发布、换版、审核、注册、拒答和数据隔离在临时 PostgreSQL schema 中验证，见 [测试目录](tests/)。

前端登录页和四个角色的首页随应用入口加载。服务对入口 HTML 使用 `no-store`。更新前已打开的页面请刷新一次，后续延迟加载页面遇到旧资源会自动尝试重新加载一次。
