"""FastAPI 入口：提供 RAG 问答、文档入库与健康检查接口。"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import httpx
import psycopg2
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import db
from .config import BASE_DIR, get_settings
from .health import build_health
from .rag import RagService
from .schemas import ChatRequest, IngestRequest

log = logging.getLogger(__name__)

STATIC_DIR = BASE_DIR / "static"
UPLOAD_SUBDIR = "uploads"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_EXTS = {".md", ".markdown", ".txt", ".pdf"}


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _friendly_error(exc: Exception) -> str:
    text = str(exc).strip()
    if isinstance(exc, httpx.TransportError) or "Connection refused" in text:
        return (
            "无法连接 Ollama 服务，请确认已执行 `ollama serve`，"
            "并检查 OLLAMA_BASE_URL 是否正确。"
        )
    if isinstance(exc, psycopg2.Error):
        if "does not exist" in text or "不存在" in text:
            return f"数据库对象不存在，请先运行 uv run python scripts/init_db.py 并完成入库。原始错误：{text}"
        if "extension" in text and "vector" in text:
            return f"数据库缺少 pgvector 扩展，请运行 uv run python scripts/init_db.py。原始错误：{text}"
        return f"数据库操作失败：{text}"
    return text[:500] or exc.__class__.__name__


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(
        level=getattr(logging, get_settings().log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )
    settings = get_settings()
    app.state.service = None  # RAG 服务单例
    app.state.init_error = None   # 初始化失败的友好错误信息

    # 创建 RagService 单例——核心
    try:
        app.state.service = await run_in_threadpool(RagService, settings) # 要连接 PostgreSQL、检查 pgvector、探测 Ollama
    except Exception as exc:
        app.state.init_error = _friendly_error(exc)
        log.warning("RAG 服务初始化失败（应用仍会启动）: %s", exc)

    if settings.auto_ingest and app.state.service is not None:
        try:
            service: RagService = app.state.service
            total = await run_in_threadpool(db.count_chunks, settings)  # 向量表里已有多少 chunk
            files = await run_in_threadpool(service.list_source_files)     # data/sop 下有多少文件
            if total == 0 and files:
                result = await run_in_threadpool(service.ingest_directory)  # 执行入库
                log.info("启动自动入库完成: %s", result)
            else:
                log.info("跳过启动自动入库（chunks=%s, files=%s）", total, len(files))
        except Exception as exc:
            log.warning("启动自动入库失败: %s", exc)

    yield


_settings = get_settings()

app = FastAPI(
    title=f"{_settings.app_name} RAG Demo",
    version=_settings.app_version,
    description=f"FastAPI + pgvector + LlamaIndex + Ollama 实现的「{_settings.app_name}」检索增强问答。",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_service(request: Request) -> RagService:
    service = getattr(request.app.state, "service", None)
    if service is not None:
        return service
    settings = get_settings()
    try:
        service = RagService(settings)
    except Exception as exc:
        request.app.state.init_error = _friendly_error(exc)
        raise HTTPException(status_code=503, detail=request.app.state.init_error) from exc
    request.app.state.service = service
    request.app.state.init_error = None
    return service


@app.exception_handler(psycopg2.Error)
async def _pg_error_handler(request: Request, exc: psycopg2.Error) -> JSONResponse:
    log.error("数据库异常: %s", exc)
    return JSONResponse(status_code=503, content={"detail": _friendly_error(exc)})


@app.exception_handler(httpx.TransportError)
async def _ollama_error_handler(request: Request, exc: httpx.TransportError) -> JSONResponse:
    log.error("Ollama 连接异常: %s", exc)
    return JSONResponse(status_code=503, content={"detail": _friendly_error(exc)})


@app.exception_handler(Exception)
async def _unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    log.exception("未处理异常: %s", exc)
    return JSONResponse(status_code=500, content={"detail": _friendly_error(exc)})


# --------------------------------------------------------------------- 基础
@app.get("/api", summary="接口索引")
def api_index() -> dict[str, Any]:
    return {
        "name": f"{_settings.app_name} RAG Demo",
        "docs": "/docs",
        "endpoints": [
            "GET  /api/health  (alias: /health)",
            "POST /api/chat",
            "POST /api/chat/stream",
            "POST /api/ingest",
            "POST /api/upload",
            "GET  /api/documents",
            "DELETE /api/documents/{doc_id}",
        ],
    }


@app.get("/health", include_in_schema=False, summary="健康检查（兼容别名）")
@app.get("/api/health", summary="健康检查")
def health(request: Request) -> dict[str, Any]:
    return build_health(get_settings(), getattr(request.app.state, "init_error", None))


# --------------------------------------------------------------------- 问答
@app.post("/api/chat", summary="智能问答（非流式）")
def chat(req: ChatRequest, request: Request) -> dict[str, Any]:
    service = get_service(request)
    return service.answer(req.question, req.top_k)


@app.post("/api/chat/stream", summary="智能问答（SSE 流式）")
def chat_stream(req: ChatRequest, request: Request) -> StreamingResponse:
    service = get_service(request)

    def event_stream() -> Iterator[str]:
        try:
            for event, payload in service.stream_answer(req.question, req.top_k):
                yield _sse(event, payload)
        except Exception as exc:
            log.exception("流式回答失败")
            yield _sse("error", {"detail": _friendly_error(exc)})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# --------------------------------------------------------------------- 入库
@app.post("/api/ingest", summary="同步 / 重建知识库目录下的文档")
def ingest(req: IngestRequest, request: Request) -> dict[str, Any]:
    service = get_service(request)
    result = service.ingest_directory(rebuild=req.rebuild)
    log.info("手动入库完成: %s", result)
    return result


@app.post("/api/upload", summary="上传文档并入库")
async def upload(request: Request, file: Annotated[UploadFile, File(...)]) -> dict[str, Any]:
    filename = Path(file.filename or "upload.txt").name
    filename = re.sub(r'[<>:"/\\|?*]', "_", filename).strip() or "upload.txt"
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"仅支持 {', '.join(sorted(ALLOWED_EXTS))} 格式的文档。",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空。")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 20MB 限制。")

    service = get_service(request)
    target_dir = service.data_dir / UPLOAD_SUBDIR
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / filename
    await run_in_threadpool(target.write_bytes, content)

    result = await run_in_threadpool(service.ingest_files, [target])
    result["saved_to"] = str(target)
    log.info("上传入库完成: %s -> %s", filename, result)
    return result


# --------------------------------------------------------------------- 文档
@app.get("/api/documents", summary="知识库文档列表")
def documents() -> dict[str, Any]:
    settings = get_settings()
    docs = db.list_documents(settings)
    return {
        "documents": docs,
        "total_documents": len(docs),
        "total_chunks": sum(d["chunks"] for d in docs),
    }


@app.delete("/api/documents/{doc_id}", summary="按文档 ID 删除向量")
def delete_document(doc_id: str) -> dict[str, Any]:
    settings = get_settings()
    deleted = db.delete_document(settings, doc_id)
    return {"doc_id": doc_id, "deleted_chunks": deleted, "total_chunks": db.count_chunks(settings)}


if STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
