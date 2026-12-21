# 5 号交付 · 可信问答与引用核对

分支 `feat/m5-trusted-qa`，开发起点为 4 号交接提交 `ca5b20d`。请先核对 [4 号依赖](../member4/README.md)。本地增量可用 `git diff ca5b20d` 和 `git status --short` 查看，后者也列出尚未跟踪的新文件。

- **6 号联调**　[HTTP 请求](workflow.http) · [实测问答 JSON](demo.json) · [真实 v1 学生页截图](answer.png)
- **8 号实验**　[六场景 A/B 记录](samples.jsonl) · [实验室近似题记录](boundaries.json) · [可调用入口](../../../experiments/member5.py)
- **1、3、4 号集成**　[路由与历史](../../../backend/chat.py) · [检索、校验](../../../backend/retrieval.py) · [向量重建](../../../backend/embeddings.py) · [四格式分块](../../../backend/knowledge.py) · [迁移](../../../backend/database.py)

## 已验证的结果

2026-12-18 在 Windows 上运行 PostgreSQL 16.16、pgvector 0.8.1、Python 3.12.7。两个模型均在本机运行，账本为 local。以下是一次独立测试库的调用结果。临时库已清理，JSON 中的 ID 用于回查本次记录，再跑时请使用新 ID。耗时是该次接口内的 `elapsed_ms`，不用于正式性能结论。

| 操作 | 模式与实际结果 | 引用定位 | 耗时 ms |
|---|---|---|---:|
| 仅关闭生成，问奖学金排名 | extract，原文含专业前 10% | [1] → V1 第 1 段 | 1804 |
| 真实生成，问奖学金排名 | generated，学年成绩排名位于专业前 10%[1] | V1 第 1 段 | 4530 |
| 申请材料交到哪里？ | generated，学生处[1] | V1 第 3 段 | 3256 |
| 申请截止日期是哪天？ | refused，缺少依据 | 空 | 1256 |
| V2 待审核，重问排名 | generated，学年成绩排名位于专业前 10%[1] | V1 第 1 段 | 3498 |
| V2 批准，重问排名 | generated，学年成绩排名位于专业前 8%[1] | V2 第 1 段 | 3344 |
| 同一会话追问“那现在呢？” | generated，学年成绩排名位于专业前 8%[1] | V2 第 1 段 | 3530 |
| 改写 V2 片段为前 90% | refused，无其他有效依据 | 空 | 353 |

同一文档 `ed24bf683baf42478cecd65801e4c60f` 的两版输入对应 [首版](../member4/award-v1.txt) 和 [修订版](../member4/award-v2.txt)。第一段的排名分别是“学年成绩排名位于专业前 10%”和“学年成绩排名位于专业前 8%”。第三段为“申请材料交至学生处。”。每条成功引用都由脚本调用 D05 对照原文，Q03 也验证了 V1 失效后隐藏旧正文。完整请求、回答、首版与换版的来源原文见 [demo.json](demo.json)。其中 502 通过缺少模型地址触发，503 通过缺少真实链适配器触发，均为故障注入。

### 容易误匹配的两类问题

用 [教学样本](../../../data/samples.json) 的实验室条文作单库对照。这里启用 BGE，关闭生成，记录两路分数与摘录或拒答。分数四舍五入到两位。

| 问题 | 关键词 | 向量余弦 | 处理 |
|---|---:|---:|---|
| 实验室开放时间是什么？ | 0.53 | 0.60 | 引用工作日 8:30 至 17:30 |
| 自习室开放时间是什么？ | 0.27 | 0.52 | 对象不同，排除并拒答 |
| 实验室允许携带饮料吗？ | 0.31 | 0.44 | 原文仅说明携带校园卡，未说明饮料，拒答 |
| 实验场所的开放时段是几点？ | 0.42 | 0.65 | 归一化同义问法后命中 |

## 复现步骤

### 1. 离线执行与数据隔离

在仓库根目录执行。Compose 改用带 pgvector 的 PostgreSQL 17 镜像，保留原有数据卷。升级先按 [数据库说明](../../数据库.md) 备份。启动时在初始化锁内创建会话、轮次、向量表和索引。数据库需要能在 public 下安装 vector 扩展，也可由数据库管理员预装。纯关键词模式可在没有扩展的 PG 上运行。此环境未安装 Docker，以下为容器启动命令，本次实际测试走下方原生 Python 路径。

~~~sh
docker compose up -d --build --wait
docker compose exec -T app python -m unittest discover -s tests -v
docker compose exec -T app python -m experiments.smoke
docker compose exec -T app python -m experiments.member5_demo
~~~

原生运行需 Python 3.12+，在虚拟环境中执行 `python -m pip install -r requirements.txt`。通过 PGHOST、PGPORT、PGUSER、PGDATABASE、PGPASSWORD 指向独立测试库，账号应能创建临时 schema。本地 Python 直接读取进程环境。使用 Compose 的数据库时，宿主端按 `compose.yaml` 的端口映射连接。不要对业务库执行篡改。测试及演示通过 `tests.isolation.isolated` 创建并清理临时 schema，真实 API 启动前还需设置首次管理员口令。

~~~sh
python -m unittest discover -s tests -v
python -m experiments.smoke
python -m experiments.member5_demo
~~~

### 2. 启用真实嵌入与生成

[本机推理脚本](../../../scripts/local_models.py) 单独运行，不增加 Web 镜像的 GPU 依赖。实测模型进程使用 Python 3.10.20、torch 2.5.1+cu121、transformers 5.5.4、fastapi 0.136.0、uvicorn 0.44.0，GPU 为 RTX 4060 Laptop。可用独立环境安装匹配硬件的 PyTorch 和上述依赖。准备 [BGE 中文权重](https://huggingface.co/BAAI/bge-small-zh-v1.5) 和 [Qwen 官方权重](https://www.modelscope.cn/models/Qwen/Qwen2.5-0.5B-Instruct) 的本地目录，需要 safetensors、配置及分词器。权重不提交。Qwen 的 model.safetensors 实测 SHA-256 为 `fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe`。

~~~powershell
python scripts/local_models.py --bge "<BGE 模型目录>" --qwen "<Qwen 模型目录>" --port 18085
~~~

模型服务只监听回环地址，供同一主机上的原生后端使用。启动另一个 PowerShell，在后端虚拟环境设置以下变量。实测用等价的 18095 端口。示例中的 local 仅用于这个无鉴权的本机服务。其他服务应使用真实服务端配置。Docker 内的回环地址指向容器自身，使用容器时请配置容器网络中可访问的受信任地址。

~~~powershell
$env:EMBEDDING_BASE_URL = 'http://127.0.0.1:18085/v1'
$env:EMBEDDING_MODEL = 'BAAI/bge-small-zh-v1.5'
$env:EMBEDDING_REVISION = '7999e1d3359715c523056ef9478215996d62a620'
$env:EMBEDDING_DIM = '512'
$env:LLM_BASE_URL = $env:EMBEDDING_BASE_URL
$env:LLM_MODEL = 'Qwen/Qwen2.5-0.5B-Instruct'
$env:LLM_API_KEY = 'local'
python -m experiments.member5_demo
~~~

首版和新版实测分别新增 3 条向量，中间重复构建写入 0 条。只测检索时清空 `LLM_API_KEY`，保留嵌入服务配置。关闭 `EMBEDDING_BASE_URL` 即选择关键词模式。已配置的嵌入服务失败返回 503，生成失败返回 502。外部嵌入服务会看到索引正文与查询，外部生成服务会看到问题和筛选后的条文。批量重建包含历史版本，实验有意保留异常文本，均应只使用获准处理这些材料的服务。

### 3. 建索引与换模型

~~~sh
python -m backend.embeddings
python -m backend.embeddings --kb-id <真实库ID>
python -m backend.embeddings --kb-id <真实库ID> --force
~~~

- 第一条增量处理所有版本，第二条限制单库，第三条强制重新编码。CLI 在独立三份样例上实测首次写 4 行、再次写 0 行。线上问答也会补建所选库中合格版本的缺失向量。第一次部署宜先批量构建。重建时核对文件、根、元数据，异常时回滚，排除问题后可重试。
- 4 号的上传入口继续返回 `(name, media_type, raw, chunks)`，转调 `knowledge.parse_file(raw, suffix)`。TXT/MD 支持 UTF-8 BOM，文字型 PDF、DOCX 按原先顺序提取，去空行，每行最多 400 字符，原始文件另存。扫描件不做 OCR。历史索引只读已存的段落，段号从 1 起，绝不重新登记摘要。
- 表 `chunk_vectors` 以模型、修订、维度、doc_id、v、chunk 为主键，记录段落 SHA-256。更换权重时先用新修订或维度重建并验证，再切换应用配置。保留旧键可回切。单批最多 32 段。BGE 用 CLS 和 L2 归一化，查询附中文检索提示。pgvector 对小库做精确余弦搜索。两路按排名融合，每路贡献为 `0.5 × 61 / (60 + 排名)`，仅关键词时权重 1。按三元组去重后取最多 3 段。融合分用于排序，不能解释成可信概率。
- 对象、属性、时间条件先作必要匹配。默认关键词相似度至少 0.13 且正文相似度至少 0.09，或向量余弦至少 0.72。这些是教学样例的启发式阈值，未在独立语料上调优。相似度、编号和数字检查不能证明所有自然语言推论都成立。

## 接口与分工

**给 6 号**　启动 `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8080`。以 `http://127.0.0.1:8080/api/v1` 为基址，使用 Bearer。新库先通过 [4 号流程](../member4/workflow.http) 建库、上传、批准。前端用 `npm ci`，在 `frontend/.env.local` 设置 `VITE_STUDENT_API=v1` 和 `VITE_MOCK=false` 后 `npm run dev`。打包时也要在构建前设置同样的环境变量。默认 Docker 网页仍适配旧业务，不能用它验收 v1。

| 接口 | 成功与异常行为 |
|---|---|
| Q01 POST /chats | 固定非空、不重复的知识库集合，拒绝不可见库。首次提问的学生页先调用此接口 |
| Q02 GET /chats | 本人会话，按更新时间倒序，可用 q 查标题。page 默认 1，size 默认 20，最大 100 |
| Q03 GET /chats/{chat_id}/turns | 本人轮次正序分页。失效快照仅保留定位与历史提示，清空正文并置 verified=false |
| Q04 DELETE /chats/{chat_id} | 删除自己的会话及轮次，返回 ok。其他用户或删除后均为 404 |
| Q05 POST /ask | question 去首尾空白后 2–300 字符。可单独传 kb_ids。指定 chat_id 时匹配本人和库集合。拒答 200 且来源为空，模型失败 502，核验不可用 503 |
| Q06 POST /ask/stream | 同一 Ask 和权限。开流前按 HTTP 报错。完整答案经引用校对后每 8 字符发送 delta，最后 done 返回完整 Answer。流中异常发 error。客户端中止时取消尚未完成的 HTTP 生成调用，不补发 Q05。学生界面仍使用 Q05 |

多轮保留最近四个问题供指代消解，不把历史答案当依据。序号 [1] 对应 sources[0]，chunk 为自然段号。生成仅使用审核有效、同步 confirmed、库和机构均启用且本轮校验通过的段落。单一来源时支持服务端补标，多个来源时按首次引用顺序重排。空引用、越界、数值不一致或模型故障按 502 处理。生成返回后再次核对来源，期间版本改变则返回 409。生成温度 0，HTTP 超时 30 秒，本地模型贪心解码最多 192 个新 token。仅在后端配置密钥。

**给 1、3 号**　Q 路由与现有 `current_user`、分页器、request_id 共用。数据库连接按 UTC 返回时间。每次业务检索写一条 question_metrics，按版本统计检查和三项摘要一致次数。启用向量时，在发送给嵌入服务之前核对输入版本。单独的实验流程保留核验前候选。local 下复用登记摘要和审核记录，D02/D03 另核对发布人、独立审核人与机构。无账号映射的旧数据只能核对历史署名及登记，无法证明真实签名身份。

真实链须由 3 号提供 `app.state.verifier(db, row) -> dict`，输入含 id、v、raw、chunks、发布元数据，返回 [V01 Check](../../前后端接口文档.md) 同名字段。须包含 doc_id、v、ledger=fisco、eligible、reasons、status、file_ok、root_ok、metadata_ok、issuer_ok、approved；若有真实回执另带 tx_hash。版本错位、核验不可用或断链按 503 处理。当前保留 main.py 对非 local 的启动保护。V01/V02、链上 B04 回读、C 组实验须等链团队接入再验收。local 没有交易哈希。

**给 8 号**　`python -m experiments.member5` 每行输出一次 JSON。在已隔离的同步实验进程中也可直接调用。

~~~python
from backend.main import session
from experiments.member5 import run_trial
from tests.isolation import isolated

with isolated(), session() as (db, ledger):
    kb = db.execute("SELECT id FROM knowledge_bases WHERE org_id='student-office'").fetchone()["id"]
    trace = run_trial(db, [kb], "奖学金申请条件是什么？", group="central", top_k=3)
    print(trace["retrieved"], trace["context"], trace["citations"], trace["verify_ms"])
~~~

- A/plain 不读登记表，verified=false。B/central 使用 PostgreSQL 核验。C/chain 需传入真实 verifier，未配置则记录 VerificationUnavailable。实验函数检查临时 schema，业务请求无法关闭验证。每个条件的原始候选包含两路分数与排名、排除原因。传入已知异常 `bad_keys=[(doc_id,v,chunk)]` 后，checked_bad 与 detected_bad 按真实检查和拦截计数。
- [预实验](samples.jsonl) 共六题、两组、各一轮，BGE 实测，生成关闭。N01 正常、P01 待审、V01 换版、F01 原件异常、C01 片段异常、U01 无依据。8 号可按 [模板](../../../experiments/results-template.csv) 加入题库真值、正确性、无效引用数和正式轮次。当前记录不计入正式三组实验。对照 [近似题](boundaries.json) 可调用 `list(experiments.member5.boundaries())`。

## 验证记录与限制

- 后端 `python -m unittest discover -s tests -v` 通过 51 项，其中 [5 号专项](../../../tests/test_qa.py) 13 项。涵盖段落与根、鉴权、越权、停库、改写、引用、历史、流取消、模型和核验故障。旧版 `python -m experiments.smoke` 通过。[测试摘要](checks.txt)
- 前端 `npm run typecheck`、`npm run build` 和 `npm test` 通过，单测 17 项。Edge 无头浏览器连接真实 v1、本地 BGE 和 Qwen，完成登录、选库、Q01 → Q05 → Q02/Q03、刷新重开及天气拒答清空旧引用。[请求记录](browser.txt) 与 [页面截图](answer.png) 来自一次独立的临时库。浏览器控制台有站点图标 favicon.ico 的 404，业务请求均为 200。
- 当前 SSE 按完整校验后的答案分段发送，首段等待模型完成。小库使用全量扫描与精确距离，未评测大库吞吐率。模型服务只用于本机课程演示。测试进程在完成后停止，未部署常驻服务。
