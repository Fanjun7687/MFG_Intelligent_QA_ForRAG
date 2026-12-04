"""RAG 核心服务：LlamaIndex + Ollama + pgvector。

本模块是整个 RAG 系统的「引擎」，承载两条主数据链路（对应 README 中的架构图）：

【链路一：文档入库】
    行业文档目录（.env 的 INDUSTRY 决定，如 data/sop/medical）文件
    → SimpleDirectoryReader 读取 → SentenceSplitter 切分
    → OllamaEmbedding 生成向量 → PGVectorStore 写入 PostgreSQL(data_<行业表>)

【链路二：问题回答】
    用户问题 → OllamaEmbedding 向量化 → pgvector Top-K 召回
    → Top-1 相似度阈值判定 → 拼装 Prompt → qwen3 生成 → 流式清洗后返回

对外由 app/main.py 中的 RagService 单例调用；数据库统计/删除等
「非向量链路」见 app/db.py。
"""

from __future__ import annotations

import hashlib  # 计算 sha1，用于生成 doc_id 和 content_hash（增量同步判重）
import logging
import re
import time  # perf_counter 统计问答耗时（latency_ms）
from collections.abc import Iterator
from pathlib import Path
from typing import Any

# LlamaIndex 中负责 "数据入口（Document, SimpleDirectoryReader）" 和 "检索引擎（VectorStoreIndex）" 的基石类，是构建任何基于文档的问答或检索系统的起点
from llama_index.core import Document, SimpleDirectoryReader, VectorStoreIndex
from llama_index.core import Settings as LlamaSettings  # LlamaIndex 全局配置入口
from llama_index.core.llms import (  # 对话消息模型与角色枚举（SYSTEM/USER）
    ChatMessage,
    MessageRole,
)
from llama_index.core.node_parser import (
    SentenceSplitter,  # 文本切分器：把 Document 切成 Node(chunk)
)
from llama_index.core.schema import NodeWithScore  # 检索结果单元 = Node + 相似度分数
from llama_index.embeddings.ollama import (
    OllamaEmbedding,  # 调用本地 Ollama 的 embedding 模型
)
from llama_index.llms.ollama import Ollama  # 调用本地 Ollama 的对话模型（支持流式）
from llama_index.vector_stores.postgres import (
    PGVectorStore,  # PostgreSQL + pgvector 向量存储
)

from . import db  # 数据库业务操作：统计、删除、清空（见 app/db.py）
from .config import (  # 从 .env 读取的全局配置与行业档案
    BASE_DIR,
    INDUSTRY_PROFILES,
    Settings,
)
from .prompts import (  # 系统提示词与用户 Prompt 拼装模板
    MEDICAL_DISCLAIMER,
    build_user_prompt,
    get_system_prompt,
)

log = logging.getLogger(__name__)

# 支持入库的文档扩展名（前端上传校验与目录扫描共用）
SOURCE_EXTS = {".md", ".markdown", ".txt", ".pdf"}

# 检索阶段两种「空结果」文案（见 README §命中判定），按行业区分：
# 知识库确实为空 → 提示先入库
EMPTY_KB_HINTS: dict[str, str] = {
    "factory": (
        "当前知识库为空，暂时无法回答。请先在右侧「知识库」面板点击「同步入库」，"
        "或把 SOP 文档放入 data/sop 目录后再试。"
    ),
    "medical": (
        "当前知识库为空，暂时无法回答。请先在右侧「知识库」面板点击「同步入库」，"
        "或把护理/诊疗规范文档放入 data/sop/medical 目录后再试。"
    ),
}
# 有文档但相似度低于阈值（未命中）→ 提示换问法，不强行作答
NO_HIT_HINTS: dict[str, str] = {
    "factory": "现有 SOP 资料中未找到相关内容。建议换一种问法，或联系工艺工程师 / 设备工程师确认。",
    "medical": "现有院内规范资料中未找到相关内容。建议换一种问法，或查阅药品说明书 / 联系主管护师或主管医师确认。",
}

# 匹配完整 <think ...>...</think > 块（跨行），用于清洗 qwen3 的思考输出
_THINK_BLOCK_RE = re.compile(r"<think\b[^>]*>.*?</think\s*>", re.IGNORECASE | re.DOTALL)
# 匹配 Markdown 一级标题「# 标题」，用于从文档正文提取展示用标题
_TITLE_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.MULTILINE)


def _char_tokenizer(text: str) -> list[str]:
    """按字符切分：对中文更直观，也避免 tiktoken 首次联网下载词表。"""
    return list(text)


def extract_title(text: str, fallback: str = "") -> str:
    match = _TITLE_RE.search(text or "")
    if match:
        return match.group(1).strip()
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line[:60]
    return fallback


def strip_think(text: str) -> str:
    """去掉 qwen3 等模型可能输出的  thinking...</think> 片段。"""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    # 没有闭合标签时，丢弃从  thinking 开始的内容
    idx = cleaned.lower().find("<think")
    if idx != -1:
        cleaned = cleaned[:idx]
    return cleaned.strip()


class ThinkFilter:
    """流式过滤  thinking...</think>，避免思考过程进入前端。"""

    def __init__(self) -> None:
        self._mode = "prefix"  # prefix -> normal / think
        self._buf = ""

    def feed(self, text: str) -> str:
        if not text:
            return ""
        if self._mode == "normal":
            return text

        if self._mode == "think":
            self._buf += text
            idx = self._buf.lower().find("</think")
            if idx == -1:
                return ""
            end = self._buf.find(">", idx)
            if end == -1:
                return ""
            rest = self._buf[end + 1 :]
            self._buf = ""
            self._mode = "normal"
            return rest.lstrip("\n")

        # prefix：先判断输出是否以  thinking 开头，再做决定
        self._buf += text
        stripped = self._buf.lstrip()
        if not stripped:
            self._buf = ""
            return ""
        if len(stripped) < 6 and "<think".startswith(stripped.lower()):
            return ""
        if stripped.lower().startswith("<think"):
            gt = stripped.find(">")
            if gt == -1:
                self._buf = stripped
                return ""
            self._buf = ""
            self._mode = "think"
            return self.feed(stripped[gt + 1 :])

        self._mode = "normal"
        out = self._buf
        self._buf = ""
        return out

    def finish(self) -> str:
        if self._mode == "prefix":
            out = self._buf
            self._buf = ""
            return out
        self._buf = ""
        return ""


class RagService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.industry = settings.industry
        # 按行业选择系统提示词与「空结果」文案
        self.system_prompt = get_system_prompt(self.industry)
        self.empty_kb_answer = EMPTY_KB_HINTS[self.industry]
        self.no_hit_answer = NO_HIT_HINTS[self.industry]
        # 医疗行业：回答末尾由后端固定拼接免责声明兜底（见 prompts.py 注释）
        self.disclaimer = MEDICAL_DISCLAIMER if self.industry == "medical" else ""

        self.data_dir = settings.data_path
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.splitter = SentenceSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            tokenizer=_char_tokenizer,
            paragraph_separator="\n\n",
        )
        self.embed_model = OllamaEmbedding(
            model_name=settings.ollama_embed_model,
            base_url=settings.ollama_base_url,
            embed_batch_size=settings.embed_batch_size,
            request_timeout=120.0,
        )
        self.llm = Ollama(
            model=settings.ollama_llm_model,
            base_url=settings.ollama_base_url,
            temperature=settings.llm_temperature,
            request_timeout=settings.llm_timeout,
            context_window=settings.llm_context_window,
            # Ollama 0.9+ 支持 think 参数；qwen3 关闭思考后响应更快更稳
            additional_kwargs={"think": False},
        )

        LlamaSettings.llm = self.llm
        LlamaSettings.embed_model = self.embed_model
        LlamaSettings.node_parser = self.splitter

        self.vector_store = PGVectorStore.from_params(
            database=settings.pg_database,
            host=settings.pg_host,
            port=str(settings.pg_port),
            user=settings.pg_user,
            password=settings.pg_password,
            table_name=settings.pg_table,
            schema_name=settings.pg_schema,
            embed_dim=settings.embed_dim,
            hnsw_kwargs={
                "hnsw_m": 16,
                "hnsw_ef_construction": 64,
                "hnsw_ef_search": 40,
                "hnsw_dist_method": "vector_cosine_ops",
            },
        )

        # 构建语义检索的核心,最核心的索引类型。它的作用是将文档内容转换为向量（Embeddings） 并存储起来，从而支持基于语义相似度的快速检索
        self.index = VectorStoreIndex.from_vector_store(
            vector_store=self.vector_store,
            embed_model=self.embed_model,
        )
        log.info(
            "RAG 服务就绪: industry=%s llm=%s embed=%s dim=%s table=%s",
            self.industry,
            settings.ollama_llm_model,
            settings.ollama_embed_model,
            settings.embed_dim,
            f"{settings.pg_schema}.{settings.pg_table}",
        )

    # ------------------------------------------------------------------ 文档
    def list_source_files(self) -> list[Path]:
        if not self.data_dir.exists():
            return []
        # 文件归属「最深匹配」的行业根目录：medical 根目录嵌套在 factory 根目录内，
        # factory 扫描 data/sop 时据此跳过子目录 medical 的文档，防止混入向量表
        roots = {
            key: (BASE_DIR / profile["data_dir"]).resolve()
            for key, profile in INDUSTRY_PROFILES.items()
        }
        files: list[Path] = []
        for path in self.data_dir.rglob("*"):
            if not (path.is_file() and path.suffix.lower() in SOURCE_EXTS):
                continue
            resolved = path.resolve()
            matched = [key for key, root in roots.items() if resolved.is_relative_to(root)]
            if matched:
                deepest = max(matched, key=lambda key: len(roots[key].parts))
                if deepest != self.industry:
                    continue
            files.append(path)
        return sorted(files)

    def _doc_id_for(self, path: Path) -> str:
        try:
            rel = path.resolve().relative_to(self.data_dir.resolve()).as_posix()
        except ValueError:
            rel = path.name
        return hashlib.sha1(rel.encode("utf-8")).hexdigest()[:12]

    def _load_documents(self, files: list[Path]) -> list[Document]:
        docs: list[Document] = []
        for path in files:
            try:
                # SimpleDirectoryReader 最便捷的本地文件加载器 自动识别多种格式 并明确支持 .pdf、.docx、.md、.csv、.pptx 以及图片、音频等多种格式，通常根据文件扩展名自动判断
                loaded = SimpleDirectoryReader(input_files=[str(path)]).load_data()
            except Exception:
                log.exception("读取文档失败，已跳过: %s", path)
                continue

            doc_id = self._doc_id_for(path)
            content_hash = hashlib.sha1(path.read_bytes()).hexdigest()[:16]
            for raw in loaded:
                text = (raw.text or "").strip()
                if not text:
                    continue
                doc = Document(
                    text=text,
                    metadata={
                        "doc_id": doc_id,
                        "content_hash": content_hash,
                        "title": extract_title(text, path.stem),
                        "file_name": path.name,
                        "source": str(path),
                    },
                )
                doc.doc_id = doc_id
                doc.excluded_embed_metadata_keys = [
                    "doc_id",
                    "content_hash",
                    "title",
                    "file_name",
                    "source",
                ]
                doc.excluded_llm_metadata_keys = ["doc_id", "content_hash", "source"]
                docs.append(doc)
        return docs

    def ingest_directory(self, rebuild: bool = False) -> dict[str, Any]:
        return self.ingest_files(self.list_source_files(), rebuild=rebuild)

    def ingest_files(self, files: list[Path], rebuild: bool = False) -> dict[str, Any]:
        valid = [
            Path(f).resolve()
            for f in files
            if Path(f).is_file() and Path(f).suffix.lower() in SOURCE_EXTS
        ]

        if rebuild:
            db.truncate_table(self.settings)
            log.info("已清空向量表 %s", self.settings.pg_table)

        existing_ids = set() if rebuild else db.list_document_ids(self.settings)

        to_ingest: list[Path] = []
        skipped = 0
        seen: set[str] = set()
        for path in valid:
            doc_id = self._doc_id_for(path)
            if doc_id in seen:
                skipped += 1
                continue
            seen.add(doc_id)
            if doc_id in existing_ids:
                # 文件内容变化时，先删旧 chunk 再重新入库
                new_hash = hashlib.sha1(path.read_bytes()).hexdigest()[:16]
                old_hash = db.get_document_hash(self.settings, doc_id)
                if old_hash == new_hash:
                    skipped += 1
                    continue
                db.delete_document(self.settings, doc_id)
            to_ingest.append(path)

        documents = self._load_documents(to_ingest)
        nodes = self.splitter.get_nodes_from_documents(documents) if documents else []
        if nodes:
            self.index.insert_nodes(nodes)
            log.info("已写入 %s 个 chunk，来源 %s 个文件", len(nodes), len(to_ingest))

        per_file: dict[str, int] = {}
        for node in nodes:
            key = str(node.metadata.get("doc_id", ""))
            per_file[key] = per_file.get(key, 0) + 1

        title_map: dict[str, dict[str, Any]] = {}
        for path in to_ingest:
            doc_id = self._doc_id_for(path)
            title_map[doc_id] = {
                "doc_id": doc_id,
                "title": path.stem,
                "file_name": path.name,
                "chunks": per_file.get(doc_id, 0),
            }

        return {
            "ingested_files": len(to_ingest),
            "skipped_files": skipped,
            "chunks": len(nodes),
            "total_chunks": db.count_chunks(self.settings),
            "files": list(title_map.values()),
        }

    # ------------------------------------------------------------------ 检索
    def retrieve(self, question: str, top_k: int | None = None) -> list[NodeWithScore]:
        k = top_k if top_k is not None else self.settings.similarity_top_k
        k = max(1, min(int(k), 20))
        retriever = self.index.as_retriever(similarity_top_k=k)
        return retriever.retrieve(question)

    def _hit_nodes(self, nodes: list[NodeWithScore]) -> list[NodeWithScore]:
        """Top-1 相似度低于阈值时视为未命中，避免无关问题用噪声片段硬答。"""
        threshold = float(self.settings.similarity_threshold or 0.0)
        if nodes and threshold > 0 and float(nodes[0].score or 0.0) < threshold:
            log.info(
                "检索未命中: top_score=%.3f < threshold=%.2f",
                float(nodes[0].score or 0.0),
                threshold,
            )
            return []
        return nodes

    @staticmethod
    def _contexts(nodes: list[NodeWithScore]) -> list[dict[str, Any]]:
        contexts: list[dict[str, Any]] = []
        for i, item in enumerate(nodes, start=1):
            md = item.node.metadata or {}
            contexts.append(
                {
                    "index": i,
                    "title": md.get("title"),
                    "file_name": md.get("file_name"),
                    "text": item.node.get_content().strip(),
                }
            )
        return contexts

    @staticmethod
    def _sources(nodes: list[NodeWithScore]) -> list[dict[str, Any]]:
        sources: list[dict[str, Any]] = []
        for i, item in enumerate(nodes, start=1):
            md = item.node.metadata or {}
            snippet = item.node.get_content().strip().replace("\n", " ")
            if len(snippet) > 180:
                snippet = snippet[:180] + "…"
            sources.append(
                {
                    "index": i,
                    "score": round(float(item.score or 0.0), 4),
                    "doc_id": md.get("doc_id"),
                    "title": md.get("title"),
                    "file_name": md.get("file_name"),
                    "snippet": snippet,
                }
            )
        return sources

    def _messages(self, question: str, nodes: list[NodeWithScore]) -> list[ChatMessage]:
        return [
            ChatMessage(role=MessageRole.SYSTEM, content=self.system_prompt),
            ChatMessage(
                role=MessageRole.USER,
                content=build_user_prompt(question, self._contexts(nodes)),
            ),
        ]

    def _with_disclaimer(self, text: str) -> str:
        """医疗行业：回答末尾固定拼接免责声明（后端兜底，避免小模型漏加）。"""
        if self.disclaimer and not text.rstrip().endswith(self.disclaimer):
            return text.rstrip() + "\n\n" + self.disclaimer
        return text

    def _disclaimer_delta(self, text: str) -> str:
        """流式场景：返回需要补发的免责声明增量（无需补发时为空串）。"""
        if self.disclaimer and not text.rstrip().endswith(self.disclaimer):
            return "\n\n" + self.disclaimer
        return ""

    # ------------------------------------------------------------------ 问答
    def answer(self, question: str, top_k: int | None = None) -> dict[str, Any]:
        question = question.strip()
        started = time.perf_counter()
        nodes = self._hit_nodes(self.retrieve(question, top_k))

        if not nodes:
            return {
                "answer": self.empty_kb_answer
                if db.count_chunks(self.settings) == 0
                else self.no_hit_answer,
                "sources": [],
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "model": self.settings.ollama_llm_model,
                "retrieved": 0,
            }

        response = self.llm.chat(self._messages(question, nodes))
        answer = strip_think(response.message.content or "")
        if not answer:
            answer = self.no_hit_answer
        else:
            answer = self._with_disclaimer(answer)

        return {
            "answer": answer,
            "sources": self._sources(nodes),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "model": self.settings.ollama_llm_model,
            "retrieved": len(nodes),
        }

    def stream_answer(
        self, question: str, top_k: int | None = None
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        question = question.strip()
        started = time.perf_counter()
        nodes = self._hit_nodes(self.retrieve(question, top_k))
        yield "sources", {"sources": self._sources(nodes), "retrieved": len(nodes)}

        if not nodes:
            text = (
                self.empty_kb_answer
                if db.count_chunks(self.settings) == 0
                else self.no_hit_answer
            )
            yield "delta", {"text": text}
            yield "done", {
                "answer": text,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "model": self.settings.ollama_llm_model,
                "retrieved": 0,
            }
            return

        think_filter = ThinkFilter()
        parts: list[str] = []
        for chunk in self.llm.stream_chat(self._messages(question, nodes)):
            piece = think_filter.feed(chunk.delta or "")
            if piece:
                parts.append(piece)
                yield "delta", {"text": piece}

        tail = think_filter.finish()
        if tail:
            parts.append(tail)
            yield "delta", {"text": tail}

        answer = strip_think("".join(parts))
        if not answer:
            answer = self.no_hit_answer
        else:
            disc = self._disclaimer_delta(answer)
            if disc:
                yield "delta", {"text": disc}
            answer = self._with_disclaimer(answer)
        yield "done", {
            "answer": answer,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "model": self.settings.ollama_llm_model,
            "retrieved": len(nodes),
        }
