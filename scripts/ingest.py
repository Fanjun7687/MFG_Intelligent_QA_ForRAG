"""命令行批量入库：把 data/sop 下的文档写入 pgvector。

用法：
    uv run python scripts/ingest.py
    uv run python scripts/ingest.py --rebuild
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Windows 控制台默认 GBK，避免个别字符导致 UnicodeEncodeError
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")

from app.config import get_settings
from app.rag import RagService


def main() -> int:
    parser = argparse.ArgumentParser(description="将 data/sop 下的 SOP 文档写入 pgvector")
    parser.add_argument("--rebuild", action="store_true", help="先清空向量表再全量导入")
    args = parser.parse_args()

    settings = get_settings()
    service = RagService(settings)
    files = service.list_source_files()
    print(f"发现 {len(files)} 个文档：")
    for f in files:
        print(f"  - {f.relative_to(service.data_dir)}")
    if not files:
        print("data/sop 下没有可导入的文档。")
        return 1

    result = service.ingest_directory(rebuild=args.rebuild)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
