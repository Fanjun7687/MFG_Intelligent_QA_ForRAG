"""初始化数据库：创建 industrial_rag 数据库并安装 pgvector 扩展。

用法：
    uv run python scripts/init_db.py
    uv run python scripts/init_db.py --host 127.0.0.1 --port 5432 --user postgres --password postgres
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Windows 控制台默认 GBK，避免个别字符导致 UnicodeEncodeError
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")

from app import db
from app.config import get_settings
from app.health import check_ollama


def _print_pgvector_help() -> None:
    print()
    print("pgvector 扩展不可用，请先安装 pgvector：")
    print("  Windows（PostgreSQL 16）：")
    print("    1. 从 https://github.com/pgvector/pgvector/releases 下载对应版本的 zip")
    print("    2. 将 vector.dll 复制到  C:\\Program Files\\PostgreSQL\\16\\lib")
    print("    3. 将 vector.control 与 vector--*.sql 复制到  C:\\Program Files\\PostgreSQL\\16\\share\\extension")
    print("    4. 重启服务：Restart-Service postgresql-x64-16")
    print("  Linux：sudo apt install postgresql-16-pgvector")
    print("  或使用 docker compose up -d（镜像已内置 pgvector）")


def main() -> int:
    parser = argparse.ArgumentParser(description="创建 industrial_rag 数据库并安装 pgvector 扩展")
    parser.add_argument("--host", help="PostgreSQL 主机，默认读取 .env")
    parser.add_argument("--port", type=int, help="PostgreSQL 端口，默认读取 .env")
    parser.add_argument("--user", help="PostgreSQL 用户名，默认读取 .env")
    parser.add_argument("--password", help="PostgreSQL 密码，默认读取 .env")
    parser.add_argument("--database", help="数据库名，默认读取 .env 中的 PG_DATABASE")
    parser.add_argument("--skip-ollama", action="store_true", help="跳过 Ollama 模型检查")
    args = parser.parse_args()

    settings = get_settings()
    if args.host:
        settings.pg_host = args.host
    if args.port:
        settings.pg_port = args.port
    if args.user:
        settings.pg_user = args.user
    if args.password:
        settings.pg_password = args.password
    if args.database:
        settings.pg_database = args.database

    print(f"目标：{settings.pg_user}@{settings.pg_host}:{settings.pg_port}/{settings.pg_database}")
    print("-" * 56)

    try:
        info = db.init_database(settings)
    except psycopg2.OperationalError as exc:
        print(f"[失败] 无法连接 PostgreSQL：{exc}")
        print("请确认：1) PostgreSQL 服务已启动；2) .env 中的 PG_HOST/PG_PORT/PG_USER/PG_PASSWORD 正确。")
        return 1
    except psycopg2.Error as exc:
        print(f"[失败] 初始化数据库出错：{exc}")
        text = str(exc).lower()
        if "vector" in text or "extension" in text or "could not open" in text:
            _print_pgvector_help()
        return 1

    print(f"[完成] 数据库 {settings.pg_database} {'已创建' if info['created'] else '已存在'}")
    print(f"[完成] pgvector 扩展版本：{info['extension_version']}")
    print(
        f"[信息] 向量表 {settings.pg_schema}.data_{settings.pg_table} "
        "将在应用首次启动 / 入库时由 LlamaIndex 自动创建"
    )

    if not args.skip_ollama:
        ollama = check_ollama(settings)
        print("-" * 56)
        if not ollama["reachable"]:
            print(f"[警告] 无法连接 Ollama（{settings.ollama_base_url}），请先运行 ollama serve")
        else:
            if ollama["llm_ready"]:
                print(f"[完成] 对话模型已就绪：{settings.ollama_llm_model}")
            else:
                print(f"[警告] 缺少对话模型，请执行：ollama pull {settings.ollama_llm_model}")
            if ollama["embed_ready"]:
                print(f"[完成] 向量模型已就绪：{settings.ollama_embed_model}")
            else:
                print(f"[警告] 缺少向量模型，请执行：ollama pull {settings.ollama_embed_model}")

    print("-" * 56)
    print("下一步：启动服务  uv run python -m uvicorn app.main:app --reload --port 8000")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
