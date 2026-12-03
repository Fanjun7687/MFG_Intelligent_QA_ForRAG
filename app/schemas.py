"""API 请求 / 响应模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000, description="用户问题")
    top_k: int | None = Field(default=None, ge=1, le=20, description="召回条数，缺省使用配置值")


class SourceItem(BaseModel):
    index: int
    score: float
    doc_id: str | None = None
    title: str | None = None
    file_name: str | None = None
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceItem]
    latency_ms: int
    model: str
    retrieved: int


class IngestRequest(BaseModel):
    rebuild: bool = Field(default=False, description="True 表示清空向量表后全量重建")


class IngestResult(BaseModel):
    ingested_files: int
    skipped_files: int
    chunks: int
    total_chunks: int
    files: list[dict[str, Any]]


class DocumentItem(BaseModel):
    doc_id: str
    title: str
    file_name: str | None = None
    chunks: int
