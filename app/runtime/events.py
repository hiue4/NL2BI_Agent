"""SSE 事件类型（C11）。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

META = "meta"
TOOL_STATUS = "tool_status"
TOOL_RESULT = "tool_result"
TEXT_DELTA = "text_delta"
CHART = "chart"
FINAL = "final"
ERROR = "error"
DONE = "done"

EVENT_NAMES: frozenset[str] = frozenset(
    {META, TOOL_STATUS, TOOL_RESULT, TEXT_DELTA, CHART, FINAL, ERROR, DONE}
)


@dataclass(frozen=True)
class SSEEvent:
    name: str
    data: dict[str, Any]

    def to_sse(self) -> str:
        return to_sse(self)


def to_sse(event: SSEEvent) -> str:
    payload = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event.name}\ndata: {payload}\n\n"
