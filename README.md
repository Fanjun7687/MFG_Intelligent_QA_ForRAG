# 医疗规范智能问答 RAG Demo

## Author:   Jason.Fan     13515358798 (同V)

基于 **FastAPI + pgvector + LlamaIndex + Ollama** 搭建的医疗规范知识库问答系统
（护理操作规范、疾病诊疗常规、专科护理与应急预案）。
所有文档、向量与推理均在本地运行，适合作为医院内网 RAG 的原型基线；
通过 `.env` 的 `INDUSTRY` 可一键切回工厂 SOP 版（见「行业切换」章节）。

## 快速使用

> 本机已完成初始化（内置 PostgreSQL 已创建、51 篇医疗文档已入库 `data_medical_chunks`）时的最短启动路径。

**日常启动（医疗问答）**：

```powershell
# 1. 若重启过电脑，先启动内置 PostgreSQL（已在运行可跳过）
powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 start

# 2. 启动服务
uv run python -m uvicorn app.main:app --reload --port 8000
```

打开 <http://127.0.0.1:8000/> 即是「医疗规范智能问答」界面——向量已入库，
**无需再点「同步入库」**，直接提问即可。

**切回工厂 SOP 问答**：

1. 修改 `.env`：`INDUSTRY=factory`；
2. 重启服务；
3. 页面点击「同步入库」（数据未变会自动跳过；若更换过 embedding 模型或切分参数，请点「重建索引」）。

> 首次初始化 / 换新电脑的完整步骤（安装依赖、拉模型、建库、入库）见下文「快速开始」；
> 行业机制的详细说明（双行业对照、新增行业三步）见「行业切换（INDUSTRY）」章节。

## 项目如何工作

本项目是一个**本地医疗规范问答 RAG** 流程，分两条主线：

1. **文档入库（建立知识库）**
    1. 读取文档：加载 data/sop/medical/ 下的规范文档（也支持接口上传）。
    2. 切分文本：用 LlamaIndex 将文档切成小文本块（chunk）。
    3. 生成向量：调用本地 Ollama 的 embedding 模型 quentinz/bge-small-zh-v1.5，把每个文本块转成向量。
    4. 存入向量库：将文本、元数据和向量写入 PostgreSQL + pgvector（data_medical_chunks 表），建立检索索引。
2. **问题回答（RAG 问答）**
    1. 接收问题：前端把用户问题发送到 FastAPI 的 /api/chat/stream。
    2. 检索相关内容：后端将问题向量化，在 pgvector 中做相似度检索，取 Top-K 相关规范片段。
    3. 命中判断：若最相关结果低于相似度阈值（默认 0.5），判定为未命中，避免脱离文档强答。
    4. 组装 Prompt：把检索到的规范片段作为上下文，与系统提示词、用户问题一起拼成 Prompt。
    5. 本地生成：调用本地 Ollama 的 qwen3:0.6b 生成回答，并过滤 <think>...</think> 思考内容。
    6. 流式返回：后端通过 SSE 推送事件——先 sources（引用来源），再多个 delta（答案增量），最后 done；异常时发送 error。
    7. 前端展示：页面实时渲染答案，并显示引用的规范来源；医疗行业回答末尾固定附免责声明（后端拼接兜底）。

整体完全本地运行：**FastAPI** 提供接口/页面，**LlamaIndex** 负责切分与检索编排，**Ollama** 提供本地模型，**PostgreSQL + pgvector** 存储和检索向量。


## 功能

- 依据规范文档回答问题，回答带 **引用编号** 与来源片段
- 医疗行业内置免责声明兜底：回答末尾固定附「以上内容仅供专业人员参考，不能替代医嘱与临床判断。」
- SSE 流式输出，首字延迟低，前端实时展示
- 文档入库：目录批量导入、单文件上传、增量同步、一键重建
- 向量存储：PostgreSQL + pgvector（HNSW 索引，余弦相似度）
- 健康检查：数据库 / pgvector 扩展 / Ollama 模型状态一目了然
- 行业切换：`.env` 一行 `INDUSTRY` 在工厂 SOP 与医疗规范间切换（独立向量表与文档目录）
- 内置 51 篇医疗示例文档：20 篇护理操作规范（NUR）、20 篇疾病诊疗要点（DIA）、
  6 篇专科常规（儿科 / 产科 / 术后）与 5 篇应急预案（CPR、误吸抢救、过敏性休克等）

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
│ data_medical_chunks│ │ bge-small-zh-v1.5  │ │ industrial_rag    │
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
| 提示词 | `app/prompts.py` | 行业系统提示词（工厂 SOP / 医疗规范）、参考资料模板、引用编号格式 |
| 配置 | `app/config.py` | 从 `.env` 读取数据库、模型、切分、检索参数；行业档案 `INDUSTRY_PROFILES` 决定表名 / 文档目录 / 应用名称 |
| 向量数据库 | PostgreSQL + pgvector | 持久化向量与 metadata，HNSW 余弦检索 |
| 模型服务 | Ollama | `bge-small-zh-v1.5` 生成向量，`qwen3:0.6b` 生成回答 |

### 数据链路一：文档入库

```text
data/sop/medical/*.md|txt|pdf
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
public.data_medical_chunks（HNSW：m=16 / ef_construction=64 / ef_search=40）
```

关键规则：

1. **文档 ID**：`sha1(相对路径)[:12]`，因此同一路径文件更新后仍是同一文档；
   `content_hash = sha1(文件字节)[:16]` 用于判断内容是否变化。
2. **增量同步**：已存在且 hash 相同 → 跳过；hash 变化 → 先删除旧 chunk，再重新入库。
3. **全量重建**：`rebuild=true` 时先 `TRUNCATE public.data_medical_chunks`，再导入全部文件。
4. **切分策略**：字符级 tokenizer（避免 tiktoken 首次联网下载词表），
   `CHUNK_SIZE=512`、`CHUNK_OVERLAP=50`，优先按空行分段。
5. **元数据**：`doc_id`、`content_hash`、`title`、`file_name`、`source` 只用于检索结果展示，
   不参与 embedding 和 LLM 上下文，避免干扰语义匹配。
6. **物理表名**：`PG_TABLE` 由 `INDUSTRY` 决定（医疗为 `medical_chunks`），
   实际对应 `public.data_medical_chunks`，`app/db.py` 会自动探测该表名。
   目录扫描按「最深匹配行业」归属文件：工厂模式扫描 `data/sop` 时会自动跳过
   子目录 `medical/`，两行业文档互不混库。
7. **上传链路**：前端上传文件 → 校验扩展名与 20MB 上限 → 保存到
   `data/sop/medical/uploads/` → 立即执行单文件增量入库。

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

- `index.as_retriever(similarity_top_k=k)` 从 `data_medical_chunks` 检索。
- 距离度量：**余弦相似度**（`vector_cosine_ops`），分数越大越相似。
- 默认召回 4 段，可按请求 `top_k` 临时覆盖（最大 20）。
- 返回的每个节点包含文本、相似度分数和 metadata（标题、文件名、doc_id）。

#### ④ 命中判定（防止硬答）

- 取召回结果 **Top-1** 的相似度与 `SIMILARITY_THRESHOLD`（默认 `0.5`）比较。
- 低于阈值 → 视为「未命中」，**不调用 LLM**，直接返回固定提示，避免用无关片段编造答案。
- 本机实测参考：
  - 与规范文档相关的问题 Top-1 通常在 **0.64 ~ 0.77**；
  - 完全无关的问题通常在 **0.34 ~ 0.41**；
  - 因此 `0.5` 能较好地区分两类；可按自己的文档集调整。
- 两种空结果文案不同：
  - 知识库确实为空 → 提示先「同步入库」；
  - 有文档但未命中 → 医疗版提示换问法或联系主管护师 / 主管医师。

#### ⑤ 上下文拼装

- 每个召回片段按顺序编号 `[1] [2] ...`，格式为：

```text
[1] 《皮内注射（药物过敏试验）操作规范（NUR-002）》（文件：NUR-002_皮内注射药物过敏试验操作规范.md）
<chunk 文本>

---

[2] 《...》
<chunk 文本>
```

- 同时生成给前端展示的 `sources`：编号、相似度、doc_id、标题、文件名、
  180 字摘要片段。
- `sources` 事件在 LLM 开始生成**之前**发送，因此前端可以先展示引用，再逐字显示答案。

#### ⑥ Prompt 约束

系统提示词（`app/prompts.py`，按 `INDUSTRY` 自动选择，医疗版为 `MEDICAL_SYSTEM_PROMPT`）强制模型：

1. 只能依据 `<参考资料>` 回答，禁止编造药品剂量、给药途径、给药频次、皮试要求、禁忌症或任何诊疗结论；
2. 数值（剂量、浓度、滴速、时间等）必须与资料完全一致，原样保留单位，严禁换算；步骤按顺序编号；
3. 引用处标注 `[1]`、`[2]`，多条资料写作 `[1][3]`；
4. 资料不足时明确说「现有院内规范资料中未找到相关内容」，并建议查阅药品说明书或联系主管护师 / 主管医师，禁止根据常识推测；
5. 高危药品、皮试、输血、过敏史核对、查对制度等安全警示必须原样保留，不得省略或简化；
6. 回答末尾固定附免责声明「以上内容仅供专业人员参考，不能替代医嘱与临床判断。」（后端还会拼接兜底，不依赖模型自觉）；
7. 回答简洁，一般不超过 300 字。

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
  "title": "皮内注射（药物过敏试验）操作规范（NUR-002）",
  "file_name": "NUR-002_皮内注射药物过敏试验操作规范.md",
  "snippet": "阳性：局部皮丘增大、出现红晕，直径大于 1cm …（最多 180 字）"
}
```

### 失败与降级

| 场景 | 表现 |
| --- | --- |
| 数据库连接失败 | `/api/health` 标记 `connected=false`；问答接口返回 503 和排查提示 |
| 缺少 `vector` 扩展 | 健康检查给出 `uv run python scripts/init_db.py` 提示 |
| Ollama 未启动 | 捕获 `httpx.TransportError`，返回「无法连接 Ollama」提示 |
| 模型未拉取 | `/api/health` 中 `llm_ready/embed_ready=false`，前端顶部状态变红 |
| 检索未命中 | 跳过 LLM，直接返回「现有院内规范资料中未找到相关内容」 |
| 流式生成异常 | 发送 `event: error`，前端在气泡内展示，不中断页面 |
| 上传格式/大小不合法 | 400 / 413，返回明确原因 |

### 当前实现边界与扩展点

- 检索为**纯向量 Top-K**，尚未加入 BM25 混合检索与 rerank；
- 单轮问答，无多轮对话与指代消解；
- 切分按字符数，适合中文规范文档，但表格/图片类 PDF 仍需预处理；
- 阈值是全局固定值，后续可按文档或业务线配置；
- 生产化可增加：查询改写、引用高亮、会话记忆等；混合检索、rerank、评测集等
  见文末「生产化建议」。

## 目录结构

```text
.
├── app/
│   ├── main.py          # FastAPI 入口与路由
│   ├── config.py        # pydantic-settings 配置与行业档案（INDUSTRY_PROFILES）
│   ├── rag.py           # LlamaIndex 服务：入库 / 检索 / 问答 / 流式
│   ├── db.py            # 建库、pgvector、文档统计与删除
│   ├── health.py        # 健康检查
│   ├── prompts.py       # 行业系统提示词（工厂 SOP / 医疗规范）
│   └── schemas.py       # 请求 / 响应模型
├── data/sop/            # 工厂 SOP 文档（INDUSTRY=factory 时使用）
│   └── medical/         # 医疗规范文档（当前默认）：NUR/DIA/PED/OBS/SUR/EMG 系列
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
> uv run python scripts/ingest.py                                  # 5. 示例文档入库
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
  -Body '{"model":"quentinz/bge-small-zh-v1.5","input":"皮试观察时间"}').embeddings[0].Count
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
>
> **内置实例不会随开机自启**：每次重启电脑后、启动服务之前，需重新执行上面的
> `start` 命令，否则页面顶部会显示「数据库未就绪」。此时无需重启后端服务——
> 重新执行 `start` 后刷新页面重试即可恢复连接；可用 `status` 命令随时确认
> 实例是否在运行。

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
| 运行任意 Python 脚本 | `uv run python scripts/ask.py 皮试观察多长时间？` |
| 启动 Web 服务 | `uv run python -m uvicorn app.main:app --reload --port 8000` |
| 查看当前解释器 | `uv run python --version` |

### 4. 配置环境变量

复制示例文件并按实际情况修改：

```powershell
Copy-Item .env.example .env
```

关键配置：

```ini
INDUSTRY=medical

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

> `INDUSTRY` 决定向量表、文档目录、应用名称与系统提示词（详见「行业切换」章节），
> `.env` 中的 `PG_TABLE` / `DATA_DIR` / `APP_NAME` 会被行业档案自动覆盖。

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

首次启动（`AUTO_INGEST=true` 且向量表为空）会自动导入 `data/sop/medical` 下的
51 篇示例文档（约 210 个 chunk），CPU 环境约需 1~3 分钟。也可以在页面右侧点击「同步入库」。

### 6. 开始提问

示例问题：

- 皮试结果阳性的判断标准是什么？观察多长时间？
- 心肺复苏的按压频率和深度是多少？
- 糖尿病血糖控制的目标值是多少？低血糖怎么处理？
- 硫酸镁治疗期间需要观察哪些指标？
- 热水袋给老人热敷水温多少合适？

## 行业切换（INDUSTRY）

项目内置**双行业档案**，`.env` 一行配置即可切换，两行业数据分表存储、互不影响：

| 配置项 | `INDUSTRY=factory` | `INDUSTRY=medical`（默认） |
| --- | --- | --- |
| 向量表 | `data_sop_chunks` | `data_medical_chunks` |
| 文档目录 | `data/sop` | `data/sop/medical` |
| 系统提示词 | `SYSTEM_PROMPT` | `MEDICAL_SYSTEM_PROMPT` |
| 应用名称 | 工厂 SOP 智能问答 | 医疗规范智能问答 |
| 目录扫描 | 自动跳过 `medical/` 子目录 | 仅扫描 `medical/` |

档案定义在 `app/config.py` 的 `INDUSTRY_PROFILES`，启动时自动覆盖
`PG_TABLE` / `DATA_DIR` / `APP_NAME`，因此 `.env` 中这三项不再单独生效。

**切换步骤**：

1. 修改 `.env`：`INDUSTRY=factory`（或 `medical`）；
2. 重启服务；
3. 首次使用该行业时点击「同步入库」（或 `uv run python scripts/ingest.py`）导入该行业文档。

**医疗行业额外行为**（`app/rag.py` / `app/prompts.py`）：

- 回答末尾由**后端固定拼接**免责声明「以上内容仅供专业人员参考，不能替代医嘱与临床判断。」，
  不依赖小模型自觉（`MEDICAL_DISCLAIMER`）；
- 拒答文案为「现有院内规范资料中未找到相关内容…建议查阅药品说明书或联系主管护师 / 主管医师」；
- 系统提示词强化医疗安全约束：剂量 / 给药途径 / 皮试 / 禁忌症禁止编造，
  数值必须与资料完全一致，高危警示原样保留。

**新增行业只需三步**：

1. `app/config.py` 的 `INDUSTRY_PROFILES` 加一条档案（向量表 / 文档目录 / 应用名称）；
2. `app/prompts.py` 写一份系统提示词，并在 `get_system_prompt()` 中注册；
3. 把文档放入新目录，启动后「同步入库」。

## 使用说明

### 导入自己的规范文档

1. 将 `.md` / `.txt` / `.pdf` 文件放入 `data/sop/medical/`（可建子目录），点击页面「同步入库」；
2. 或在页面底部「上传规范文档」直接上传；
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
> - 把文件直接拷贝到 `data/sop/medical/`，或修改了已有文档内容 → 点「**同步入库**」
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
uv run python scripts/ask.py 皮试结果阳性的判断标准是什么？
```

会打印答案、耗时、召回片段与相似度，便于评估检索质量。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 数据库 / pgvector / Ollama 状态 |
| GET | `/health` | 健康检查别名，便于容器/K8s 探活 |
| POST | `/api/chat` | 非流式问答 |
| POST | `/api/chat/stream` | SSE 流式问答 |
| POST | `/api/ingest` | 同步 / 重建当前行业知识库目录下的文档 |
| POST | `/api/upload` | 上传文档并入库（multipart） |
| GET | `/api/documents` | 文档与 chunk 列表 |
| DELETE | `/api/documents/{doc_id}` | 删除文档的全部向量 |

### 非流式问答

```powershell
$body = @{ question = "皮试结果阳性的判断标准是什么？"; top_k = 4 } | ConvertTo-Json
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/chat `
  -ContentType "application/json; charset=utf-8" `
  -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

响应：

```json
{
  "answer": "皮试结果阳性的判断标准如下：\n1. 局部皮丘增大、出现红晕，直径大于 1cm，或伴伪足、痒感；严重者可出现过敏性休克表现。[1]\n\n以上内容仅供专业人员参考，不能替代医嘱与临床判断。",
  "sources": [
    {
      "index": 1,
      "score": 0.8123,
      "doc_id": "a1b2c3d4e5f6",
      "title": "皮内注射（药物过敏试验）操作规范（NUR-002）",
      "file_name": "NUR-002_皮内注射药物过敏试验操作规范.md",
      "snippet": "阳性：局部皮丘增大、出现红晕，直径大于 1cm …"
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
  -d "{\"question\":\"心肺复苏的按压频率和深度是多少？\"}"
```

事件顺序与各事件的字段说明，见上文「架构 › SSE 事件协议」。

### 上传文档

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/upload -F "file=@data/sop/medical/新增规范.md"
```

## 关键参数与调优

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `CHUNK_SIZE` | 512 | 按字符切分，中文规范文档建议 400~800 |
| `CHUNK_OVERLAP` | 50 | chunk 重叠字符数 |
| `SIMILARITY_TOP_K` | 4 | 召回条数，增大可提升召回但增加 prompt 长度 |
| `SIMILARITY_THRESHOLD` | 0.5 | Top-1 相似度低于该值视为未命中；设为 0 关闭 |
| `EMBED_DIM` | 512 | 必须与 embedding 模型输出维度一致 |
| `LLM_TEMPERATURE` | 0.1 | 事实型问答保持低温度 |
| `AUTO_INGEST` | true | 启动时向量表为空则自动导入 |

### 更换 embedding 模型

1. 修改 `.env` 中的 `OLLAMA_EMBED_MODEL` 与 `EMBED_DIM`
   （`bge-m3` 为 1024 维，`bge-large-zh-v1.5` 为 1024 维）；
2. 删除旧向量表（LlamaIndex 的物理表名是 `data_<PG_TABLE>`，由 `INDUSTRY` 决定，
   医疗行业为 `data_medical_chunks`，工厂版为 `data_sop_chunks`）：

   ```sql
   DROP TABLE IF EXISTS data_medical_chunks;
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
- 文档版本管理、权限过滤（按科室 / 院区隔离知识库）
- 混合检索 + rerank，建立离线评测集（Recall@K、答案正确率）
- 异步任务队列处理大批量入库，避免阻塞请求
- pgvector 索引参数调优，定期 `VACUUM ANALYZE`
- 模型切换为更大参数量（如 `qwen3:4b/8b`）并接入 GPU

## 行业延伸：双行业之外还能做什么

本项目的本质是一个**通用的「文档知识问答」骨架**——目前灌入了工厂 SOP 与医疗规范两套语料。
RAG 流程（入库 → 切分 → 向量检索 → 拼装提示词 → 生成）与行业无关，而
「完全本地运行、带引用溯源、未命中即拒答」三个特性，恰好是多数行业知识库的刚需。
医疗行业即是按上文「新增行业三步」落地的第一个延伸样板：提示词特化
（剂量 / 皮试 / 禁忌不编造、数值完全一致、高危警示原样保留）、独立向量表与文档目录、
后端免责声明兜底。

### 换一套文档即可复用的场景

| 行业/领域 | 典型文档 | 与规程问答场景的相似度 |
| --- | --- | --- |
| 实验/质检机构 | 检测标准、CNAS 体系文件、作业指导书 | ★★★ 换个名字的 SOP |
| 建筑/工程 | 施工工艺标准、安全规程、验收规范 | ★★★ 高危作业规程已有文档原型 |
| 能源/电力/化工 | 操作票、两票三制、HSE 规程、应急预案 | ★★★ 「安全警示原样保留」规则提示词已内置 |
| IT 运维 | 故障处理 runbook、变更流程、部署手册 | ★★☆ 结构相同，文档更偏命令 |
| 物业 | 设备维保规程、应急预案 | ★★★ 与设备点检 SOP 几乎一致 |
| 法律/合规 | 法条、合同模板、内部合规制度 | ★★☆ 引用溯源天然重要 |
| 金融/保险 | 产品条款、监管文件、审批流程 | ★★☆ 拒答机制很关键 |
| 政务 | 政策文件、办事指南 | ★★☆ 适合大厅自助终端 |
| 客服/售后 | 产品 FAQ、售后政策 | ★☆☆ 提示词改为「话术风格」即可 |

### 每个场景要改什么

即上文「行业切换 › 新增行业只需三步」，再按需调整：

| 改动点 | 位置 | 说明 |
| --- | --- | --- |
| 相似度阈值 | `.env` 的 `SIMILARITY_THRESHOLD` | 条款/法规类建议 0.35~0.4，操作规程 0.5 |
| 切分大小 | `.env` 的 `CHUNK_SIZE` | 条文类建议 300~400，让「一条 = 一个 chunk」 |

### 想把某个行业做深，才需要的扩展

对应上文「生产化建议」，按需引入：

- **表格解析**：参数表、剂量表、费率表是行业文档的核心（复杂 PDF 表格需预处理）；
- **混合检索 + rerank**：法条、标准编号（如 GB 50016-2014）需要精确匹配，纯向量检索会漏；
- **多知识库隔离**：按科室 / 事业部 / 门店分库并做权限过滤（本项目已按行业分表，
  同一思路可推广到院区 / 车间级）；
- **多轮对话**：客服、政务咨询场景需要追问上下文。

### 落地路径

- **快速验证**：换文档 + 写一份系统提示词 + 调阈值，半天可跑出可演示原型
  （本仓库的 medical 行业即为此路径的示范，51 篇示例文档可直接替换为院内真实规程）；
- **优先推荐行业**：医疗、质检、建筑安全、能源化工——与「规程类文档 + 高准确要求 + 引用溯源」的需求完全重合，几乎零改造；
- **框架最大卖点不变**：对数据敏感（内网、合规）行业，本地化知识问答它都是合适的底座。
