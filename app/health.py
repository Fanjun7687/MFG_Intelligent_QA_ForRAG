"""健康检查：数据库、Ollama 与模型可用性。"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from . import db
from .config import Settings

log = logging.getLogger(__name__)


def check_ollama(settings: Settings) -> dict[str, Any]:
    url = settings.ollama_base_url.rstrip("/") + "/api/tags"
    info: dict[str, Any] = {
        "reachable": False,
        "url": settings.ollama_base_url,
        "models": [],
        "llm_ready": False,
        "embed_ready": False,
        "error": None,
    }
    try:
        resp = httpx.get(url, timeout=3.0)
        resp.raise_for_status()
        names = [m.get("name", "") for m in resp.json().get("models", [])]
        info["reachable"] = True
        info["models"] = names

        def _has(model: str) -> bool:
            return any(
                n == model or n == f"{model}:latest" or n.split(":")[0] == model
                for n in names
            )

        info["llm_ready"] = _has(settings.ollama_llm_model)
        info["embed_ready"] = _has(settings.ollama_embed_model)
    except Exception as exc:
        info["error"] = str(exc).strip()
    return info


def build_health(settings: Settings, service_error: str | None = None) -> dict[str, Any]:
    db_info = db.vector_status(settings)
    ollama_info = check_ollama(settings)

    healthy = (
        db_info["connected"]
        and db_info["extension"] is not None
        and ollama_info["reachable"]
        and ollama_info["llm_ready"]
        and ollama_info["embed_ready"]
        and not service_error
    )

    hints: list[str] = []
    if not db_info["connected"]:
        hints.append(
            "无法连接 PostgreSQL，请确认服务已启动，并检查 .env 中的 PG_* 配置；"
            "首次使用请运行 uv run python scripts/init_db.py。"
        )
    elif db_info["extension"] is None:
        hints.append("数据库未安装 pgvector 扩展，请运行 uv run python scripts/init_db.py 或手工执行 CREATE EXTENSION vector;")
    if not ollama_info["reachable"]:
        hints.append("无法连接 Ollama，请确认 ollama serve 正在运行。")
    else:
        if not ollama_info["llm_ready"]:
            hints.append(f"未找到对话模型 {settings.ollama_llm_model}，请执行 ollama pull {settings.ollama_llm_model}。")
        if not ollama_info["embed_ready"]:
            hints.append(f"未找到向量模型 {settings.ollama_embed_model}，请执行 ollama pull {settings.ollama_embed_model}。")
    if service_error:
        hints.append(f"RAG 服务初始化失败：{service_error}")

    return {
        "status": "ok" if healthy else "degraded",
        "app": {"name": settings.app_name, "version": settings.app_version},
        "database": db_info,
        "ollama": ollama_info,
        "config": {
            "industry": settings.industry,
            "industry_label": settings.industry_label,
            "llm_model": settings.ollama_llm_model,
            "embed_model": settings.ollama_embed_model,
            "embed_dim": settings.embed_dim,
            "similarity_top_k": settings.similarity_top_k,
            "similarity_threshold": settings.similarity_threshold,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "data_dir": str(settings.data_path),
        },
        "hints": hints,
    }
