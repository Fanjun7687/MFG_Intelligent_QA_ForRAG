# 工厂 SOP 智能问答 RAG Demo

## Author:   Jason.Fan     13515358798 (同V)

基于 **FastAPI + pgvector + LlamaIndex + Ollama** 搭建的工厂端 SOP 知识库问答系统。  
所有文档、向量与推理均在本地运行，适合作为企业内网 RAG 的原型基线。

## 项目如何工作

本项目是一个**本地工厂 SOP 问答 RAG** 流程，分两条主线：

1. **文档入库（建立知识库）**
    1. 读取文档：加载 data/sop/ 下的 SOP 文档（也支持接口上传）。
    2. 切分文本：用 LlamaIndex 将文档切成小文本块（chunk）。
    3. 生成向量：调用本地 Ollama 的 embedding 模型 quentinz/bge-small-zh-v1.5，把每个文本块转成向量。
    4. 存入向量库：将文本、元数据和向量写入 PostgreSQL + pgvector（data_sop_chunks 表），建立检索索引。
2. **问题回答（RAG 问答）**
    1. 接收问题：前端把用户问题发送到 FastAPI 的 /api/chat/stream。
    2. 检索相关内容：后端将问题向量化，在 pgvector 中做相似度检索，取 Top-K 相关 SOP 片段。
    3. 命中判断：若最相关结果低于相似度阈值（默认 0.5），判定为未命中，避免脱离文档强答。
    4. 组装 Prompt：把检索到的 SOP 片段作为上下文，与系统提示词、用户问题一起拼成 Prompt。
    5. 本地生成：调用本地 Ollama 的 qwen3:0.6b 生成回答，并过滤 <think>...</think> 思考内容。
    6. 流式返回：后端通过 SSE 推送事件——先 sources（引用来源），再多个 delta（答案增量），最后 done；异常时发送 error。
    7. 前端展示：页面实时渲染答案，并显示引用的 SOP 来源。

整体完全本地运行：**FastAPI** 提供接口/页面，**LlamaIndex** 负责切分与检索编排，**Ollama** 提供本地模型，**PostgreSQL + pgvector** 存储和检索向量。


## 功能

- 依据 SOP 文档回答问题，回答带 **引用编号** 与来源片段
- SSE 流式输出，首字延迟低，前端实时展示
- 文档入库：目录批量导入、单文件上传、增量同步、一键重建
- 向量存储：PostgreSQL + pgvector（HNSW 索引，余弦相似度）
- 健康检查：数据库 / pgvector 扩展 / Ollama 模型状态一目了然
- 内置 5 篇工厂示例 SOP（回流焊、注塑换模、来料检验、设备点检、有限空间）

## 技术栈

| 层 | 技术 |
| --- | --- |
| Web 框架 | FastAPI + Uvicorn |
| 向量数据库 | PostgreSQL 16 + pgvector |
| RAG 框架 | LlamaIndex（`PGVectorStore` / `VectorStoreIndex` / `SentenceSplitter`） |
| 推理服务 | Ollama |
| 对话模型 | `qwen3:0.6b` |
| 向量模型 | `bge-small-zh-v1.5`（512 维，中文） |
| 前端 | 原生 HTML / CSS / JS（无构建步骤） |
| 依赖管理 | uv（`pyproject.toml` + `uv.lock`，Python 3.13） |

> 说明：Ollama 官方模型库中没有裸名 `bge-small-zh`，本项目使用社区镜像
> `quentinz/bge-small-zh-v1.5`（即 BAAI/bge-small-zh-v1.5，512 维）。
> 如果你的环境已有其他等价镜像，修改 `.env` 中的 `OLLAMA_EMBED_MODEL` 即可。

## 模型选型建议

> 本节是选型参考，不改变当前默认模型。项目仍默认使用 `qwen3:0.6b`，适合低配演示和链路验证。

### 结论

- **Demo / 流程验证**：`qwen3:0.6b` 合适，启动快、占用低。
- **内部试用 / 生产问答**：不建议用 0.6B，至少 `qwen3:4b`，优先 `qwen3:8b`。
- RAG 场景应使用 **chat / instruct** 模型，不要使用原始 base 预训练模型。
- 当前默认配置已通过 `think=False` 关闭 Qwen3 思考输出，并保留后端清洗逻辑。

### 0.6B 的主要局限

| 方面 | 表现 |
| --- | --- |
| 指令跟随 | 容易忽略「只根据参考资料回答」「不知道就说不知道」 |
| 多片段整合 | Top-K 跨段落归纳时容易漏条件、漏步骤 |
| 引用 | 编号可能错位或张冠李戴 |
| 长上下文 | 8192 上下文下中间信息容易丢失 |
| 拒答 | 检索未命中时仍可能强行编答案 |
| 中文长答 | 步骤多、条件多时组织能力有限 |

### 什么情况下 0.6B 够用

- 问题简单，答案基本在单个 chunk 内。
- 只用于演示、内网低配机器或纯 CPU 环境。
- 有严格相似度阈值、引用展示和人工复核。
- 不追求多文档归纳和复杂推理。

### 选型参考

| 场景 | 建议模型 | 显存参考（Q4） | 说明 |
| --- | --- | --- | --- |
| 纯 Demo / CPU | `qwen3:0.6b` | 1GB 左右 | 跑通链路，速度快 |
| 低配验证 | `qwen3:1.7b` | 2~3GB | 比 0.6B 稳一些 |
| **推荐默认** | `qwen3:4b` | 4~6GB | 质量和成本比较平衡 |
| 生产可用 | `qwen3:8b` | 6~8GB | 回答完整度和指令跟随明显更好 |
| 高质量 | `qwen3:14b` | 10GB+ | 需要更好的 GPU |

> 显存为 Q4 量化下的粗略估计，实际还受量化方式、上下文长度和并发影响。

### 如何切换

```bash
ollama pull qwen3:4b
```

```env
OLLAMA_LLM_MODEL=qwen3:4b
```

重启服务即可，无需修改代码。`app/config.py` 和 `app/rag.py` 都从环境变量读取模型名。

如果显存紧张，可以调小上下文窗口：

```env
LLM_CONTEXT_WINDOW=4096
```

### 上线前评估

建议准备 30~50 条真实问题，至少观察以下指标：

- 答案正确率
- 引用是否正确
- 该拒答时是否正确拒答
- P95 响应延迟

根据评估结果再决定是否继续增大模型，而不是只看参数量。

## 架构

### 组件总览

```text
┌──────────────────────────┐
│ static/index.html        │  聊天 UI · 文档管理 · SSE 渲染
└────────────┬─────────────┘
             │ HTTP / SSE
┌────────────▼─────────────────────────────────────────────┐
│ FastAPI（app/main.py）                                    │
│ 路由 · Pydantic 校验 · 上传 · SSE 编码 · 统一异常处理       │
└───────┬──────────────────────────────────┬───────────────┘
        │                                  │
┌───────▼───────────────────┐      ┌───────▼────────────────┐
│ RagService（app/rag.py）   │      │ db.py                  │
│ 入库 · 检索 · 阈值 · 问答   │      │ 健康检查 · 统计 · 删除  │
└───┬────────────────┬──────┘      └────────┬───────────────┘
    │                │                      │
    │ LlamaIndex     │ HTTP                 │ psycopg2
┌───▼────────────┐ ┌─▼──────────────────┐ ┌▼──────────────────┐
│ PGVectorStore  │ │ Ollama             │ │ PostgreSQL 16     │
│ data_sop_chunks│ │ bge-small-zh-v1.5  │ │ industrial_rag    │
│ HNSW + cosine  │ │ qwen3:0.6b         │ │ pgvector 0.6.2    │
└────────────────┘ └────────────────────┘ └───────────────────┘
```

> `PGVectorStore` 内部同样通过 SQL 访问 PostgreSQL。上图把它单列，是为了区分
> 「向量检索链路」和「业务统计/删除链路」。

### 组件职责

| 组件 | 代码位置 | 职责 |
| --- | --- | --- |
| Web 前端 | `static/index.html` | 提问、SSE 增量渲染、引用展示、文档列表、上传/删除 |
| API 层 | `app/main.py` | 路由、请求校验、上传落盘、SSE 封装、异常转友好提示 |
| RAG 服务 | `app/rag.py` | 文档解析与切分、向量入库、检索、命中判定、Prompt 拼装、LLM 调用、流式过滤 |
| 数据访问 | `app/db.py` | 建库、`vector` 扩展、物理表探测、chunk/文档统计、按文档删除、清空表 |
| 提示词 | `app/prompts.py` | 系统约束、参考资料模板、引用编号格式 |
| 配置 | `app/config.py` | 从 `.env` 读取数据库、模型、切分、检索参数 |
| 向量数据库 | PostgreSQL + pgvector | 持久化向量与 metadata，HNSW 余弦检索 |
| 模型服务 | Ollama | `bge-small-zh-v1.5` 生成向量，`qwen3:0.6b` 生成回答 |

### 数据链路一：文档入库

```text
data/sop/*.md|txt|pdf
        │
        │ SimpleDirectoryReader  (数据加载器,自动识别多种格式)
        ▼
Document（metadata: doc_id / content_hash / title / file_name）
        │
        │ SentenceSplitter（按字符切分，512 / overlap 50）
        ▼
Node chunks
        │
        │ OllamaEmbedding（bge-small-zh-v1.5，512 维，batch=10）
        ▼
PGVectorStore.insert_nodes()
        ▼
public.data_sop_chunks（HNSW：m=16 / ef_construction=64 / ef_search=40）
```

关键规则：

1. **文档 ID**：`sha1(相对路径)[:12]`，因此同一路径文件更新后仍是同一文档；
   `content_hash = sha1(文件字节)[:16]` 用于判断内容是否变化。
2. **增量同步**：已存在且 hash 相同 → 跳过；hash 变化 → 先删除旧 chunk，再重新入库。
3. **全量重建**：`rebuild=true` 时先 `TRUNCATE public.data_sop_chunks`，再导入全部文件。
4. **切分策略**：字符级 tokenizer（避免 tiktoken 首次联网下载词表），
   `CHUNK_SIZE=512`、`CHUNK_OVERLAP=50`，优先按空行分段。
5. **元数据**：`doc_id`、`content_hash`、`title`、`file_name`、`source` 只用于检索结果展示，
   不参与 embedding 和 LLM 上下文，避免干扰语义匹配。
6. **物理表名**：`PG_TABLE=sop_chunks` 实际对应 `public.data_sop_chunks`，
   `app/db.py` 会自动探测该表名。
7. **上传链路**：前端上传文件 → 校验扩展名与 20MB 上限 → 保存到
   `data/sop/uploads/` → 立即执行单文件增量入库。

### 数据链路二：问题回答（重点）

```text
用户
 │ ① POST /api/chat/stream  {"question": "...", "top_k": 4}
 ▼
浏览器 ──► FastAPI ──► RagService
                         │ ② question → 查询向量（Ollama /api/embed）
                         │ ③ pgvector Top-K 召回（默认 4 段）
                         │ ④ 命中阈值判断（Top-1 score ≥ 0.5）
                         │ ⑤ 拼装参考资料 + 系统提示词
                         │ ⑥ qwen3:0.6b 流式生成
                         ▼
浏览器 ◄── SSE：sources → delta × N → done
```

#### ① 请求进入

- 前端 `ask()` 先置 `busy`，防止重复提交，然后请求 `POST /api/chat/stream`。
- `ChatRequest` 校验：`question` 长度 1~2000，`top_k` 可选范围 1~20。
- `get_service(request)` 获取启动时创建的单例 `RagService`；
  若初始化失败（数据库/Ollama 不可用），返回 503 和友好提示。
- 同步接口通过线程池执行，避免阻塞事件循环；流式接口返回
  `StreamingResponse(media_type="text/event-stream")`。

#### ② 问题向量化

- 使用与入库**完全相同**的 `bge-small-zh-v1.5` 模型，保证查询向量和文档向量在同一空间。
- 调用 Ollama 的 embedding 接口，输出 **512 维**向量。
- 问题先 `strip()`，空问题在 API 层已被校验拦截。

#### ③ 向量召回

- `index.as_retriever(similarity_top_k=k)` 从 `data_sop_chunks` 检索。
- 距离度量：**余弦相似度**（`vector_cosine_ops`），分数越大越相似。
- 默认召回 4 段，可按请求 `top_k` 临时覆盖（最大 20）。
- 返回的每个节点包含文本、相似度分数和 metadata（标题、文件名、doc_id）。

#### ④ 命中判定（防止硬答）

- 取召回结果 **Top-1** 的相似度与 `SIMILARITY_THRESHOLD`（默认 `0.5`）比较。
- 低于阈值 → 视为「未命中」，**不调用 LLM**，直接返回固定提示，避免用无关片段编造答案。
- 本机实测参考：
  - 与 SOP 相关的问题 Top-1 通常在 **0.64 ~ 0.77**；
  - 完全无关的问题通常在 **0.34 ~ 0.41**；
  - 因此 `0.5` 能较好地区分两类；可按自己的文档集调整。
- 两种空结果文案不同：
  - 知识库确实为空 → 提示先「同步入库」；
  - 有文档但未命中 → 提示换问法或联系工程师。

#### ⑤ 上下文拼装

- 每个召回片段按顺序编号 `[1] [2] ...`，格式为：

```text
[1] 《回流焊作业指导书（SOP-SMT-001）》（文件：SOP-SMT-001_回流焊作业指导书.md）
<chunk 文本>

---

[2] 《...》
<chunk 文本>
```

- 同时生成给前端展示的 `sources`：编号、相似度、doc_id、标题、文件名、
  180 字摘要片段。
- `sources` 事件在 LLM 开始生成**之前**发送，因此前端可以先展示引用，再逐字显示答案。

#### ⑥ Prompt 约束

系统提示词（`app/prompts.py`）强制模型：

1. 只能依据 `<参考资料>` 回答，禁止编造参数和步骤；
2. 使用简体中文，步骤编号、参数保留单位和公差；
3. 引用处标注 `[1]`、`[2]`，多条资料写作 `[1][3]`；
4. 资料不足时明确说「现有 SOP 资料中未找到相关内容」，禁止猜测；
5. 安全、停机、LOTO 等警示必须原样保留；
6. 回答简洁，一般不超过 300 字。

用户消息结构：

```text
<参考资料>
[1] 《...》
...
</参考资料>

<问题>
用户问题
</问题>

请依据上述参考资料回答问题，并在引用处标注编号。
```

> 这是一个**单轮、无会话记忆**的实现：每次提问都独立完成
> 「向量化 → 检索 → 拼 Prompt → 生成」，不携带上一轮对话历史。

#### ⑦ 模型生成

- 模型：`qwen3:0.6b`，`temperature=0.1`（事实型问答保持低随机性）。
- `context_window=8192`，请求超时 180 秒。
- 通过 `additional_kwargs={"think": False}` 关闭 qwen3 的思考输出；
  即使模型仍输出 `<think ...> ... </think >` 片段，后端还有二次清洗（见下一步）。

#### ⑧ 流式清洗与 SSE 编码

- `stream_chat()` 逐块返回文本；`ThinkFilter` 状态机负责：
  - 识别输出是否以 ` thinking` 开头；
  - 丢弃 ` thinking ... </think>` 区间；
  - 只把可见答案作为 `delta` 发送。
- 非流式接口 `/api/chat` 使用正则 `strip_think()` 做同样的清洗。
- 每个 SSE 事件格式：

```text
event: <事件名>
data: <JSON>

```

- 响应头包含 `Cache-Control: no-cache`、`X-Accel-Buffering: no`，避免代理缓冲导致“伪流式”。

#### ⑨ 前端渲染

1. 收到 `sources`：显示「已检索 N 段资料，正在生成…」；
2. 收到 `delta`：追加文本，显示闪烁光标并自动滚动；
3. 收到 `done`：移除光标，展示耗时、模型、引用数量，并生成可折叠的引用列表；
4. 收到 `error`：在气泡内显示错误信息，不影响已输出内容。

#### ⑩ 结束与统计

`done` 事件的字段说明见下文「SSE 事件协议」。  
当前链路**不写问答日志**，每次请求结束后即释放上下文，便于后续接入审计或评测。

### SSE 事件协议

| 事件 | 触发时机 | 主要字段 | 前端行为 |
| --- | --- | --- | --- |
| `sources` | 检索完成、生成之前 | `sources[]`、`retrieved` | 展示召回数量，准备引用面板 |
| `delta` | LLM 每产生一段可见文本 | `text` | 追加到答案气泡 |
| `done` | 生成结束 | `answer`、`latency_ms`、`model`、`retrieved` | 展示耗时/模型/引用 |
| `error` | 检索或生成异常 | `detail` | 气泡内显示错误提示 |

`sources[]` 单项结构：

```json
{
  "index": 1,
  "score": 0.7432,
  "doc_id": "6080af8711ed",
  "title": "来料检验规范（SOP-QC-003）",
  "file_name": "SOP-QC-003_来料检验规范.md",
  "snippet": "AQL 抽样标准 …（最多 180 字）"
}
```

### 失败与降级

| 场景 | 表现 |
| --- | --- |
| 数据库连接失败 | `/api/health` 标记 `connected=false`；问答接口返回 503 和排查提示 |
| 缺少 `vector` 扩展 | 健康检查给出 `uv run python scripts/init_db.py` 提示 |
| Ollama 未启动 | 捕获 `httpx.TransportError`，返回「无法连接 Ollama」提示 |
| 模型未拉取 | `/api/health` 中 `llm_ready/embed_ready=false`，前端顶部状态变红 |
| 检索未命中 | 跳过 LLM，直接返回「现有 SOP 资料中未找到相关内容」 |
| 流式生成异常 | 发送 `event: error`，前端在气泡内展示，不中断页面 |
| 上传格式/大小不合法 | 400 / 413，返回明确原因 |

### 当前实现边界与扩展点

- 检索为**纯向量 Top-K**，尚未加入 BM25 混合检索与 rerank；
- 单轮问答，无多轮对话与指代消解；
- 切分按字符数，适合中文 SOP，但表格/图片类 PDF 仍需预处理；
- 阈值是全局固定值，后续可按文档或业务线配置；
- 生产化可增加：查询改写、引用高亮、会话记忆等；混合检索、rerank、评测集等
  见文末「生产化建议」。

## 目录结构

```text
.
├── app/
│   ├── main.py          # FastAPI 入口与路由
│   ├── config.py        # pydantic-settings 配置
│   ├── rag.py           # LlamaIndex 服务：入库 / 检索 / 问答 / 流式
│   ├── db.py            # 建库、pgvector、文档统计与删除
│   ├── health.py        # 健康检查
│   ├── prompts.py       # 中文 SOP 提示词
│   └── schemas.py       # 请求 / 响应模型
├── data/sop/            # 示例 SOP 文档（可替换为真实文档）
├── scripts/
│   ├── init_db.py       # 创建数据库 + vector 扩展
│   ├── ingest.py        # 命令行批量入库
│   ├── ask.py           # 命令行问答调试
│   ├── dev_pg.ps1       # 一键启动内置 PostgreSQL 16 + pgvector（免安装）
│   ├── bootstrap.ps1    # uv sync（创建环境并安装依赖）
│   └── run.ps1          # 启动开发服务器（uv run）
├── static/index.html    # 聊天前端
├── docker-compose.yml   # 可选：带 pgvector 的 PostgreSQL
├── pyproject.toml       # uv 项目配置与依赖声明
├── uv.lock              # 依赖锁定文件（保证可复现）
├── .python-version      # Python 版本（3.13）
├── requirements.txt     # pip 兼容清单
└── .env.example
```

## 快速开始

> **最短路径（本机零安装 PostgreSQL）**：在项目根目录依次执行
>
> ```powershell
> powershell -ExecutionPolicy Bypass -File scripts/bootstrap.ps1   # 1. uv sync 安装依赖
> ollama pull qwen3:0.6b                                           # 2. 拉模型（已拉过可跳过）
> ollama pull quentinz/bge-small-zh-v1.5
> powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 start # 3. 启动内置 PostgreSQL
> uv run python scripts/init_db.py                                 # 4. 建库 + vector 扩展
> uv run python scripts/ingest.py                                  # 5. 示例 SOP 入库
> powershell -ExecutionPolicy Bypass -File scripts/run.ps1         # 6. 启动服务
> ```
>
> 然后打开 <http://127.0.0.1:8000/>。下面各节是可以按需调整的详细说明。

### 0. 环境要求

- Python 3.10 ~ 3.13
- [uv](https://docs.astral.sh/uv/)（依赖与环境管理，推荐最新版）
- PostgreSQL 14+ 并安装 [pgvector](https://github.com/pgvector/pgvector)，
  **或**直接使用「方案 A」的内置 PostgreSQL（免安装）
- [Ollama](https://ollama.com/) 已在本地运行
- 建议内存 ≥ 8GB（qwen3:0.6b 很小，CPU 即可运行）

### 1. 拉取 Ollama 模型

```powershell
ollama pull qwen3:0.6b
ollama pull quentinz/bge-small-zh-v1.5
ollama list
```

确认输出中包含这两个模型。`bge-small-zh-v1.5` 只有约 48MB，首次拉取很快。

验证向量维度是否为 512：

```powershell
(Invoke-RestMethod -Method Post http://127.0.0.1:11434/api/embed `
  -ContentType "application/json" `
  -Body '{"model":"quentinz/bge-small-zh-v1.5","input":"回流焊峰值温度"}').embeddings[0].Count
```

### 2. 准备 PostgreSQL + pgvector

#### 方案 A：一键内置 PostgreSQL（推荐，免安装）

没有安装 PostgreSQL 或 Docker 时，可直接使用内置的 PostgreSQL 16 + pgvector
（来自 `pgserver` wheel，只使用其中的数据库二进制）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 start
```

脚本会（首次运行时）自动完成：

1. 下载 `pgserver` 到 `%LOCALAPPDATA%\industrial-rag\pgserver`；
2. 初始化数据目录 `%LOCALAPPDATA%\industrial-rag\pgdata`；
3. 在 `127.0.0.1:5432` 启动 PostgreSQL（用户 `postgres`，`trust` 免密）。

该端口与 `.env` 默认的 `PG_PORT=5432` 一致，无需修改配置。常用命令：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 status
powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 stop
powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 remove  # 停止并删除数据
```

> 注意：方案 A 需要 Python 依赖环境，首次使用请先执行 `uv sync`
> （或 `scripts/bootstrap.ps1`，见第 3 步）。
> 该实例仅用于开发/演示；生产环境请使用方案 B 或 C。

#### 方案 B：本机 PostgreSQL（Windows）

1. 安装 PostgreSQL 16（安装时记住 `postgres` 用户密码）。
2. 安装 pgvector：
   - 从 <https://github.com/pgvector/pgvector/releases> 下载 Windows 版 zip；
   - 将 `vector.dll` 复制到 `C:\Program Files\PostgreSQL\16\lib`；
   - 将 `vector.control`、`vector--*.sql` 复制到
     `C:\Program Files\PostgreSQL\16\share\extension`；
   - 重启服务：
     ```powershell
     Restart-Service postgresql-x64-16
     ```
3. 若 `psql` 不在 PATH，可使用
   `C:\Program Files\PostgreSQL\16\bin\psql.exe`。

#### 方案 C：Docker（镜像已内置 pgvector）

```powershell
docker compose up -d
```

容器将 PostgreSQL 暴露在宿主机 **5433** 端口，数据库 `industrial_rag` 自动创建，
vector 扩展由 `docker/init.sql` 自动安装。使用该方案时请修改 `.env`：

```ini
PG_PORT=5433
```

#### 创建数据库与扩展

```powershell
uv run python scripts/init_db.py
```

脚本会：连接 PostgreSQL → 创建 `industrial_rag`（若不存在）→ 执行
`CREATE EXTENSION vector` → 检查 Ollama 模型。

也可以手工执行：

```sql
CREATE DATABASE industrial_rag;
\c industrial_rag
CREATE EXTENSION IF NOT EXISTS vector;
```

### 3. 安装 Python 依赖（uv）

项目使用 [uv](https://docs.astral.sh/uv/) 管理虚拟环境与依赖，版本锁定在 `uv.lock`。
未安装 uv 时先执行：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

然后在项目根目录：

```powershell
uv sync
```

`uv sync` 会按 `.python-version`（3.13）准备 Python、创建 `.venv`，并按 `uv.lock`
安装全部依赖。`pyproject.toml` 已默认使用阿里云 PyPI 镜像，国内下载较快。

也可以使用封装脚本（内部同样是 `uv sync`）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/bootstrap.ps1
```

> 如需使用 pip 作为回退方案：先 `python -m venv .venv`，再
> `pip install -r requirements.txt`（`requirements.txt` 仅作兼容清单）。

常用 uv 命令速查：

| 目的 | 命令 |
| --- | --- |
| 安装 / 同步依赖 | `uv sync` |
| 添加新依赖 | `uv add <包名>` |
| 升级并重新锁定 | `uv lock --upgrade` |
| 运行任意 Python 脚本 | `uv run python scripts/ask.py 回流焊的峰值温度是多少？` |
| 启动 Web 服务 | `uv run python -m uvicorn app.main:app --reload --port 8000` |
| 查看当前解释器 | `uv run python --version` |

### 4. 配置环境变量

复制示例文件并按实际情况修改：

```powershell
Copy-Item .env.example .env
```

关键配置：

```ini
PG_HOST=127.0.0.1
PG_PORT=5432
PG_USER=postgres
PG_PASSWORD=你的密码
PG_DATABASE=industrial_rag

OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_LLM_MODEL=qwen3:0.6b
OLLAMA_EMBED_MODEL=quentinz/bge-small-zh-v1.5
EMBED_DIM=512

SIMILARITY_TOP_K=4
SIMILARITY_THRESHOLD=0.5
AUTO_INGEST=true
```

### 5. 启动服务

推荐直接使用 uv（无需手动激活环境，`uv run` 会自动同步依赖）：

```powershell
uv run python -m uvicorn app.main:app --reload --port 8000
```

或使用封装脚本：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/run.ps1
```

> 本文所有 Python 命令均通过 `uv run python` 执行，无需手动激活 `.venv`。

打开：

- 聊天界面：<http://127.0.0.1:8000/>
- Swagger 文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>

首次启动（`AUTO_INGEST=true` 且向量表为空）会自动导入 `data/sop` 下的 5 篇示例
SOP，CPU 环境约需 30~90 秒。也可以在页面右侧点击「同步入库」。

### 6. 开始提问

示例问题：

- 回流焊的峰值温度和 217℃ 以上时间要求是多少？
- 注塑机换模前需要做哪些能量隔离措施？
- 来料检验的 AQL 抽样标准是什么？
- 有限空间作业气体检测的合格范围是多少？
- 设备日点检包含哪些项目？

## 使用说明

### 导入自己的 SOP

1. 将 `.md` / `.txt` / `.pdf` 文件放入 `data/sop/`（可建子目录），点击页面「同步入库」；
2. 或在页面底部「上传 SOP 文档」直接上传；
3. 或使用命令行：

```powershell
uv run python scripts/ingest.py            # 增量导入
uv run python scripts/ingest.py --rebuild  # 清空后全量重建
```

> **页面上传无需再点「同步入库」或「重建索引」**：上传接口在保存文件后会立即
> 执行单文件增量入库，看到「已上传并入库：xxx（N 段）」提示即可直接提问。
>
> 需要手动操作的场景：
>
> - 把文件直接拷贝到 `data/sop/`，或修改了已有文档内容 → 点「**同步入库**」
>   （增量：只处理新增 / 有变化的文件，未变化的自动跳过）；
> - 更换 embedding 模型、修改 `EMBED_DIM`，或调整切分参数
>   `CHUNK_SIZE` / `CHUNK_OVERLAP` → 点「**重建索引**」（清空向量表后全量重建，
>   详见下节「重建索引」）。

增量规则（文档 ID 生成、内容 hash 判重、旧 chunk 删除重建）见「架构 › 数据链路一」。
注意：删除磁盘文件不会自动删除向量，需使用「重建索引」或在页面上删除对应文档。

### 重建索引

修改切分参数、更换 embedding 模型或向量维度后，必须重建：

```powershell
uv run python scripts/ingest.py --rebuild
```

或在页面点击「重建索引」。

### 命令行调试

```powershell
uv run python scripts/ask.py 回流焊的峰值温度是多少？
```

会打印答案、耗时、召回片段与相似度，便于评估检索质量。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 数据库 / pgvector / Ollama 状态 |
| GET | `/health` | 健康检查别名，便于容器/K8s 探活 |
| POST | `/api/chat` | 非流式问答 |
| POST | `/api/chat/stream` | SSE 流式问答 |
| POST | `/api/ingest` | 同步 / 重建 `data/sop` 文档 |
| POST | `/api/upload` | 上传文档并入库（multipart） |
| GET | `/api/documents` | 文档与 chunk 列表 |
| DELETE | `/api/documents/{doc_id}` | 删除文档的全部向量 |

### 非流式问答

```powershell
$body = @{ question = "回流焊的峰值温度是多少？"; top_k = 4 } | ConvertTo-Json
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/chat `
  -ContentType "application/json; charset=utf-8" `
  -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

响应：

```json
{
  "answer": "回流焊的峰值温度为 245℃，允许范围 245±5℃ [1]。…",
  "sources": [
    {
      "index": 1,
      "score": 0.8123,
      "doc_id": "a1b2c3d4e5f6",
      "title": "回流焊作业指导书（SOP-SMT-001）",
      "file_name": "SOP-SMT-001_回流焊作业指导书.md",
      "snippet": "峰值温度 245℃ 245±5℃ …"
    }
  ],
  "latency_ms": 2640,
  "model": "qwen3:0.6b",
  "retrieved": 4
}
```

### 流式问答（SSE）

```powershell
curl.exe -N -X POST http://127.0.0.1:8000/api/chat/stream `
  -H "Content-Type: application/json" `
  -d "{\"question\":\"回流焊的峰值温度是多少？\"}"
```

事件顺序与各事件的字段说明，见上文「架构 › SSE 事件协议」。

### 上传文档

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/upload -F "file=@data/sop/新增SOP.md"
```

## 关键参数与调优

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `CHUNK_SIZE` | 512 | 按字符切分，中文 SOP 建议 400~800 |
| `CHUNK_OVERLAP` | 50 | chunk 重叠字符数 |
| `SIMILARITY_TOP_K` | 4 | 召回条数，增大可提升召回但增加 prompt 长度 |
| `SIMILARITY_THRESHOLD` | 0.5 | Top-1 相似度低于该值视为未命中；设为 0 关闭 |
| `EMBED_DIM` | 512 | 必须与 embedding 模型输出维度一致 |
| `LLM_TEMPERATURE` | 0.1 | 事实型问答保持低温度 |
| `AUTO_INGEST` | true | 启动时向量表为空则自动导入 |

### 更换 embedding 模型

1. 修改 `.env` 中的 `OLLAMA_EMBED_MODEL` 与 `EMBED_DIM`
   （`bge-m3` 为 1024 维，`bge-large-zh-v1.5` 为 1024 维）；
2. 删除旧向量表（LlamaIndex 的物理表名是 `data_<PG_TABLE>`）：

   ```sql
   DROP TABLE IF EXISTS data_sop_chunks;
   ```

3. 重启服务并重新入库（`rebuild`）。向量维度不一致时 PostgreSQL 会报
   `expected 512 dimensions, not 1024`。

### 提升回答质量

- 给文档加规范标题（`# 标题`），标题会写入元数据并在引用中展示；
- 把「参数表」保留为 Markdown 表格，chunk 更容易命中数值；
- 将 `SIMILARITY_TOP_K` 调到 5~6，并在提示词中要求"找不到就说找不到"；
- 生产环境建议增加重排（rerank）与混合检索（详见文末「生产化建议」）；
- 对长文档按章节拆分文件，避免一个 chunk 混杂多个主题。

## 常见问题

**1. `extension "vector" is not available` / `could not open extension control file`**

pgvector 未安装或未重启 PostgreSQL。按「方案 B」复制文件并重启服务，然后执行
`CREATE EXTENSION vector;`。方案 A（内置实例）和方案 C（Docker）已自动处理。

**2. `connection refused` / `password authentication failed`**

- 确认 PostgreSQL 服务运行：`Get-Service *postgres*`
- 检查 `.env` 中的 `PG_HOST/PG_PORT/PG_USER/PG_PASSWORD`
- 可手动验证：`psql -U postgres -h 127.0.0.1 -d industrial_rag -c "select 1"`

**3. `model "xxx" not found` / Ollama 返回 404**

模型名必须与 `ollama list` 一致，注意社区镜像带有用户名前缀：

```powershell
ollama pull quentinz/bge-small-zh-v1.5
```

**4. `expected 512 dimensions, not 1024`**

更换了 embedding 模型但没改 `EMBED_DIM` 或没重建表。见「更换 embedding 模型」。

**5. 回答很慢**

- 首次请求需要加载模型，属正常现象；
- CPU 推理 qwen3:0.6b 通常 1~5 秒/回答；
- 可减少 `SIMILARITY_TOP_K`、缩短 `CHUNK_SIZE`；
- 有 GPU 时 Ollama 会自动加速。

**6. 回答说"未找到相关内容"**

- 确认页面右侧文档列表非空、`/api/health` 中 `chunks > 0`；
- 点击「重建索引」；
- 换用更贴近文档措辞的问题，或把 `SIMILARITY_TOP_K` 调大；
- 若问题本身较边缘但确有依据，可适当降低 `SIMILARITY_THRESHOLD`（如 0.4）。

**7. Windows 控制台中文乱码**

```powershell
chcp 65001
```

**8. 端口 8000 被占用**

```powershell
uv run python -m uvicorn app.main:app --port 8010
```

**9. `uv : 无法将“uv”项识别为 cmdlet`**

uv 未安装或未加入 PATH。安装后**重新打开终端**：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**10. `uv sync` 很慢或无法解析依赖**

`pyproject.toml` 已配置阿里云镜像。若你的网络无法访问该镜像，删除其中的
`[[tool.uv.index]]` 段，改用官方 PyPI 后重新执行 `uv lock && uv sync`。

## 生产化建议

本 Demo 重点是打通链路，上线前建议补充：

- 接口鉴权（JWT / 内网网关）、上传文件类型与大小校验、审计日志
- 文档版本管理、权限过滤（按车间/工段隔离知识库）
- 混合检索 + rerank，建立离线评测集（Recall@K、答案正确率）
- 异步任务队列处理大批量入库，避免阻塞请求
- pgvector 索引参数调优，定期 `VACUUM ANALYZE`
- 模型切换为更大参数量（如 `qwen3:4b/8b`）并接入 GPU
