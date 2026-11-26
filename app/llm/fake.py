"""确定性假模型：让 Tool Loop 与评测可以在无网络、无 Key 的情况下测试。"""

from __future__ import annotations

from typing import Any

from app.errors import AppError, ErrorCode
from app.llm.base import ModelReply


class FakeModel:
    """按脚本顺序返回预设回复；脚本耗尽视为上游异常。"""

    def __init__(self, replies: list[ModelReply]) -> None:
        self._replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelReply:
        self.calls.append({"messages": list(messages), "tools": list(tools)})
        if len(self.calls) > len(self._replies):
            raise AppError(ErrorCode.E_UPSTREAM_FAILED, "fake model script exhausted")
        return self._replies[len(self.calls) - 1]
