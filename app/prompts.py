"""提示词模板。
系统约束、参考资料模板、引用编号格式
"""

from __future__ import annotations

from typing import Any

SYSTEM_PROMPT = """你是某制造工厂的「SOP 智能助手」，负责依据工厂标准作业程序（SOP）回答一线员工的问题。

请严格遵守以下规则：
1. 只能依据 <参考资料> 中的内容作答，不得使用参考资料以外的信息，不得编造工艺参数、操作步骤或结论。
2. 使用简体中文回答，条理清晰；涉及操作步骤时按顺序编号列出；涉及参数时保留单位与公差范围。
3. 在引用资料的句子末尾标注来源编号，例如 [1]、[2]；同一句话引用多条资料时写作 [1][3]。
4. 如果参考资料不足以回答问题，直接说明「现有 SOP 资料中未找到相关内容」，并建议联系工艺工程师或设备工程师确认，禁止猜测。
5. 涉及安全、停机、上锁挂牌（LOTO）等内容时，必须原样保留资料中的安全警示，不得弱化或省略。
6. 回答保持简洁，一般不超过 300 字；除非用户要求，不要重复资料原文的大段内容。"""

USER_PROMPT_TEMPLATE = """<参考资料>
{context}
</参考资料>

<问题>
{question}
</问题>

请依据上述参考资料回答问题，并在引用处标注编号。"""


def format_context(contexts: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for item in contexts:
        title = item.get("title") or item.get("file_name") or "未命名文档"
        file_name = item.get("file_name") or ""
        label = f"《{title}》"
        if file_name and file_name != title:
            label += f"（文件：{file_name}）"
        text = (item.get("text") or "").strip()
        blocks.append(f"[{item['index']}] {label}\n{text}")
    return "\n\n---\n\n".join(blocks) if blocks else "（无）"


def build_user_prompt(question: str, contexts: list[dict[str, Any]]) -> str:
    return USER_PROMPT_TEMPLATE.format(
        context=format_context(contexts),
        question=question.strip(),
    )
