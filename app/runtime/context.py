"""多轮上下文：滑动窗口 + 大结果裁剪（T19）。

原则：对话语义继承，业务事实不继承——历史只用于理解"刚才在聊什么"。
"""

from __future__ import annotations

import json
from typing import Any

TRUNCATED_MARK = "...[已截断]"


def truncate_tool_result(content: str, max_chars: int) -> str:
    if len(content) <= max_chars:
        return content
    call_id = ""
    try:
        parsed = json.loads(content)
        call_id = str(parsed.get("call_id", ""))
    except (json.JSONDecodeError, TypeError, AttributeError):
        pass
    payload = {
        "call_id": call_id,
        "truncated": True,
        "preview": content[: max(0, max_chars - 64)],
        "note": TRUNCATED_MARK,
    }
    return json.dumps(payload, ensure_ascii=False)


def _split_turns(history: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    turns: list[list[dict[str, Any]]] = []
    for message in history:
        if message.get("role") == "user" or not turns:
            turns.append([message])
        else:
            turns[-1].append(message)
    return turns


def build_context(
    *,
    history: list[dict[str, Any]],
    window_turns: int,
    max_chars: int,
    system_prompt: str,
) -> list[dict[str, Any]]:
    """只保留最近 window_turns 轮，并裁剪超长工具结果。"""
    turns = _split_turns(history)[-window_turns:]
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for turn in turns:
        for message in turn:
            if message.get("role") == "tool":
                messages.append(
                    {
                        **message,
                        "content": truncate_tool_result(str(message.get("content", "")), max_chars),
                    }
                )
            else:
                messages.append(dict(message))
    return messages
