"""手写 Tool Loop（T12）：模型 → 工具 → 回写 → 再模型。

刻意不引入编排框架：每一步的入参、结果与错误都要能被看到、能进审计。
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError

from app.contracts.evidence import verify_chart_spec
from app.errors import AppError, ErrorCode
from app.llm.base import ChatModel, ToolCallRequest
from app.policy import Intent, PolicyDecision
from app.prompts import build_tool_descriptions
from app.runtime.events import (
    CHART,
    FINAL,
    TOOL_RESULT,
    TOOL_STATUS,
    SSEEvent,
)
from app.tools.impl import ToolContext, run_tool
from app.tools.names import TOOL_DISPLAY
from app.tools.schemas import ChartSpec, ToolResult

CHART_BLOCK_RE = re.compile(r"```chart\s*(\{.*?\})\s*```", re.DOTALL)

UNSUPPORTED_TEXT = "目前支持查询一段时间的明细，趋势分析还不支持。可以把问题缩小到具体时间段，比如「最近 7 天各区域的订单量」。"


class TurnResult(BaseModel):
    content: str
    charts: list[ChartSpec] = Field(default_factory=list)
    dropped_charts: list[str] = Field(default_factory=list)
    tool_results: dict[str, ToolResult] = Field(default_factory=dict)
    llm_calls: int = 0
    elapsed_ms: int = 0


def extract_chart_specs(content: str) -> tuple[str, list[ChartSpec]]:
    """从正文里剥离 ```chart 代码块，返回（纯文本, 图表列表）。"""
    specs: list[ChartSpec] = []
    for match in CHART_BLOCK_RE.finditer(content):
        try:
            specs.append(ChartSpec.model_validate(json.loads(match.group(1))))
        except (json.JSONDecodeError, ValidationError):
            continue
    return CHART_BLOCK_RE.sub("", content).strip(), specs


def _assistant_tool_message(reply_tool_calls: list[ToolCallRequest]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": call.call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments, ensure_ascii=False),
                },
            }
            for call in reply_tool_calls
        ],
    }


def _tool_message(result: ToolResult, tool_call_id: str) -> dict[str, Any]:
    """tool_call_id 必须回填**模型给的 id**，否则 OpenAI 兼容接口会 400。

    注意：`result.call_id` 是服务端为证据绑定生成的 id，二者不是一回事。
    """
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": result.model_dump_json(exclude={"args_normalized"}),
    }


def run_turn(
    *,
    model: ChatModel,
    ctx: ToolContext,
    decision: PolicyDecision,
    messages: list[dict[str, Any]],
    emit: Callable[[SSEEvent], None],
    max_llm_steps: int = 6,
) -> TurnResult:
    started = time.perf_counter()

    if decision.intent is Intent.unsupported:
        emit(SSEEvent(FINAL, {"content": UNSUPPORTED_TEXT, "chart_count": 0}))
        return TurnResult(
            content=UNSUPPORTED_TEXT, llm_calls=0, elapsed_ms=_elapsed_ms(started)
        )

    tools = build_tool_descriptions(decision.allowed_tools)
    tool_results: dict[str, ToolResult] = {}
    llm_calls = 0

    for _ in range(max_llm_steps):
        reply = model.complete(messages, tools)
        llm_calls += 1

        if reply.tool_calls:
            messages.append(_assistant_tool_message(reply.tool_calls))
            for call in reply.tool_calls:
                emit(SSEEvent(TOOL_STATUS, {"action": TOOL_DISPLAY.get(call.name, "正在处理")}))
                result = run_tool(ctx, call.name, call.arguments)
                tool_results[result.call_id] = result
                emit(
                    SSEEvent(
                        TOOL_RESULT,
                        {
                            "call_id": result.call_id,
                            "tool": result.tool,
                            "query_fingerprint": result.query_fingerprint,
                            "result_hash": result.result_hash,
                            "row_count": result.row_count,
                            "complete": result.complete,
                        },
                    )
                )
                messages.append(_tool_message(result, call.call_id))
            continue

        text, charts = extract_chart_specs(reply.content)
        kept: list[ChartSpec] = []
        dropped: list[str] = []
        for chart in charts:
            outcome = verify_chart_spec(chart, tool_results)
            if outcome.ok:
                kept.append(chart)
                emit(SSEEvent(CHART, chart.model_dump(mode="json")))
            else:
                dropped.append(outcome.reason)

        emit(SSEEvent(FINAL, {"content": text, "chart_count": len(kept)}))
        return TurnResult(
            content=text,
            charts=kept,
            dropped_charts=dropped,
            tool_results=tool_results,
            llm_calls=llm_calls,
            elapsed_ms=_elapsed_ms(started),
        )

    raise AppError(ErrorCode.E_UPSTREAM_FAILED, f"exceeded max_llm_steps={max_llm_steps}")


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
