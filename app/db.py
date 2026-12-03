"""PostgreSQL / pgvector 辅助操作。
建库、vector 扩展、物理表探测、chunk/文档统计、按文档删除、清空表

注意：LlamaIndex 的 PGVectorStore 会把表名写成 ``data_<PG_TABLE>``
（例如 PG_TABLE=sop_chunks 时，物理表为 data_sop_chunks）。
这里自动探测物理表名，兼容不同版本的命名差异。

向量表由 PGVectorStore 自动创建，本模块只负责：
- 创建数据库与 vector 扩展
- 健康检查 / 文档统计 / 按文档删除 / 清空表
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg2
from psycopg2 import sql

from .config import Settings

log = logging.getLogger(__name__)


@contextmanager
def connection(settings: Settings, dbname: str | None = None) -> Iterator[Any]:
    conn = psycopg2.connect(
        host=settings.pg_host,
        port=settings.pg_port,
        user=settings.pg_user,
        password=settings.pg_password,
        dbname=dbname or settings.pg_database,
        connect_timeout=5,
        application_name="industrial-rag",
    )
    conn.autocommit = True
    try:
        yield conn
    finally:
        conn.close()


def _table_candidates(settings: Settings) -> list[str]:
    # LlamaIndex 的物理表名是 data_<table_name>；同时兼容手工建表的情况
    return list(dict.fromkeys([f"data_{settings.pg_table}", settings.pg_table]))


def _resolve_table(cur: Any, settings: Settings) -> str | None:
    for name in _table_candidates(settings):
        cur.execute(
            "SELECT to_regclass(%s) IS NOT NULL",
            (f"{settings.pg_schema}.{name}",),
        )
        if cur.fetchone()[0]:
            return name
    return None


def _table(settings: Settings, name: str) -> sql.Composed:
    return sql.SQL("{}.{}").format(
        sql.Identifier(settings.pg_schema),
        sql.Identifier(name),
    )


def database_exists(settings: Settings) -> bool:
    with connection(settings, dbname="postgres") as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (settings.pg_database,))
        return cur.fetchone() is not None


def init_database(settings: Settings) -> dict[str, Any]:
    """创建数据库（若不存在）并安装 vector 扩展。"""
    created = False
    if settings.pg_database != "postgres" and not database_exists(settings):
        with connection(settings, dbname="postgres") as conn, conn.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE DATABASE {} ENCODING 'UTF8'").format(
                    sql.Identifier(settings.pg_database)
                )
            )
        created = True
        log.info("已创建数据库 %s", settings.pg_database)

    with connection(settings) as conn, conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        row = cur.fetchone()
        if not row:
            raise RuntimeError("vector 扩展创建失败，pgvector 可能未正确安装。")
        version = row[0]

    return {"created": created, "extension_version": version}


def table_exists(settings: Settings) -> bool:
    with connection(settings) as conn, conn.cursor() as cur:
        return _resolve_table(cur, settings) is not None


def count_chunks(settings: Settings) -> int:
    with connection(settings) as conn, conn.cursor() as cur:
        name = _resolve_table(cur, settings)
        if name is None:
            return 0
        cur.execute(sql.SQL("SELECT count(*) FROM {}").format(_table(settings, name)))
        return int(cur.fetchone()[0])


def count_documents(settings: Settings) -> int:
    with connection(settings) as conn, conn.cursor() as cur:
        name = _resolve_table(cur, settings)
        if name is None:
            return 0
        cur.execute(
            sql.SQL("SELECT count(DISTINCT metadata_->>'doc_id') FROM {}").format(
                _table(settings, name)
            )
        )
        return int(cur.fetchone()[0])


def list_document_ids(settings: Settings) -> set[str]:
    with connection(settings) as conn, conn.cursor() as cur:
        name = _resolve_table(cur, settings)
        if name is None:
            return set()
        cur.execute(
            sql.SQL("SELECT DISTINCT metadata_->>'doc_id' FROM {}").format(
                _table(settings, name)
            )
        )
        return {row[0] for row in cur.fetchall() if row[0]}


def list_documents(settings: Settings) -> list[dict[str, Any]]:
    with connection(settings) as conn, conn.cursor() as cur:
        name = _resolve_table(cur, settings)
        if name is None:
            return []
        cur.execute(
            sql.SQL(
                """
                SELECT COALESCE(metadata_->>'doc_id', '') AS doc_id,
                       COALESCE(metadata_->>'title', metadata_->>'file_name', '未命名文档') AS title,
                       metadata_->>'file_name' AS file_name,
                       count(*) AS chunks
                FROM {}
                GROUP BY 1, 2, 3
                ORDER BY 2
                """
            ).format(_table(settings, name))
        )
        rows = cur.fetchall()
    return [
        {"doc_id": r[0], "title": r[1], "file_name": r[2], "chunks": int(r[3])}
        for r in rows
    ]


def get_document_hash(settings: Settings, doc_id: str) -> str | None:
    with connection(settings) as conn, conn.cursor() as cur:
        name = _resolve_table(cur, settings)
        if name is None:
            return None
        cur.execute(
            sql.SQL(
                "SELECT metadata_->>'content_hash' FROM {} "
                "WHERE metadata_->>'doc_id' = %s LIMIT 1"
            ).format(_table(settings, name)),
            (doc_id,),
        )
        row = cur.fetchone()
        return row[0] if row else None


def delete_document(settings: Settings, doc_id: str) -> int:
    with connection(settings) as conn, conn.cursor() as cur:
        name = _resolve_table(cur, settings)
        if name is None:
            return 0
        cur.execute(
            sql.SQL("DELETE FROM {} WHERE metadata_->>'doc_id' = %s").format(
                _table(settings, name)
            ),
            (doc_id,),
        )
        return int(cur.rowcount)


def truncate_table(settings: Settings) -> None:
    with connection(settings) as conn, conn.cursor() as cur:
        name = _resolve_table(cur, settings)
        if name is None:
            return
        cur.execute(sql.SQL("TRUNCATE TABLE {}").format(_table(settings, name)))


def vector_status(settings: Settings) -> dict[str, Any]:
    """健康检查：数据库连通性、vector 扩展、向量表与 chunk 数量。"""
    expected = f"{settings.pg_schema}.{_table_candidates(settings)[0]}"
    info: dict[str, Any] = {
        "connected": False,
        "database": settings.pg_database,
        "extension": None,
        "table": expected,
        "table_exists": False,
        "chunks": 0,
        "documents": 0,
        "error": None,
    }
    try:
        with connection(settings) as conn, conn.cursor() as cur:
            info["connected"] = True
            cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            row = cur.fetchone()
            info["extension"] = row[0] if row else None

            name = _resolve_table(cur, settings)
            info["table_exists"] = name is not None
            if name is not None:
                info["table"] = f"{settings.pg_schema}.{name}"
                cur.execute(sql.SQL("SELECT count(*) FROM {}").format(_table(settings, name)))
                info["chunks"] = int(cur.fetchone()[0])
                cur.execute(
                    sql.SQL("SELECT count(DISTINCT metadata_->>'doc_id') FROM {}").format(
                        _table(settings, name)
                    )
                )
                info["documents"] = int(cur.fetchone()[0])
    except Exception as exc:
        info["error"] = str(exc).strip()
    return info
