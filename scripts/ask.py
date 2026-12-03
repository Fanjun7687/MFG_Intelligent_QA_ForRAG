"""命令行提问，便于不启动 Web 服务时调试 RAG 效果。

用法：
    uv run python scripts/ask.py 回流焊的峰值温度是多少？
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Windows 控制台默认 GBK，回答中可能出现 H₂S 等 GBK 不支持的字符
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")

from app.config import get_settings
from app.rag import RagService


def main() -> int:
    question = " ".join(sys.argv[1:]).strip()
    if not question:
        print("用法：uv run python scripts/ask.py <问题>")
        return 1

    service = RagService(get_settings())
    result = service.answer(question)
    print("\n回答：")
    print(result["answer"])
    print(f"\n耗时 {result['latency_ms']}ms · 模型 {result['model']} · 引用 {result['retrieved']} 段")
    for src in result["sources"]:
        print(f"  [{src['index']}] {src['title']} ({src['file_name']}) 相似度={src['score']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
