"""工具注册表：工具名的唯一来源（C12 依赖它校验策略）。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Callable

from app.contracts.canonical import canonical_json
from app.tools.impl import run_tool
from app.tools.names import TOOL_DISPLAY
from app.tools.schemas import (
    AnalyzeCurrentDataArgs,
    QueryCurrentPriceArgs,
    QueryOrdersArgs,
    ResolveEntityArgs,
    ToolArgs,
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[ToolArgs]
    handler: Callable[..., Any]


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="resolve_entity",
        description=(
            "把用户口语里的商品/区域/品类名映射到系统主数据，返回候选列表。"
            "查数之前先用它确认实体；多个候选时不要自行选择，应向用户追问。"
        ),
        args_model=ResolveEntityArgs,
        handler=run_tool,
    ),
    ToolSpec(
        name="query_current_price",
        description=(
            "查询当前生效的售价（已按 大促价 > 日常价 取唯一一行）。"
            "只返回有界明细，complete=false 表示还有更多数据未返回。"
        ),
        args_model=QueryCurrentPriceArgs,
        handler=run_tool,
    ),
    ToolSpec(
        name="query_orders",
        description=(
            "查询订单明细，支持最多 90 天的日期区间。只返回有界明细，"
            "complete=false 时不得声称结果完整。"
        ),
        args_model=QueryOrdersArgs,
        handler=run_tool,
    ),
    ToolSpec(
        name="analyze_current_data",
        description=(
            "对当前售价或订单做受治理聚合（分组统计）。任何需要求和/平均/计数/"
            "排名的问题都必须用这个工具，不要用明细自行加总。"
        ),
        args_model=AnalyzeCurrentDataArgs,
        handler=run_tool,
    ),
)

_TOOLS_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOLS}


def get_spec(name: str) -> ToolSpec:
    return _TOOLS_BY_NAME[name]


def _openai_schema(spec: ToolSpec) -> dict[str, Any]:
    schema = spec.args_model.model_json_schema()
    schema.pop("title", None)
    return schema


def list_tools(allowed: frozenset[str]) -> list[dict[str, Any]]:
    """按本轮允许的工具集输出 OpenAI tools 格式。"""
    unknown = set(allowed) - set(_TOOLS_BY_NAME)
    if unknown:
        raise ValueError(f"policy 引用了未注册的工具: {sorted(unknown)}")
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": _openai_schema(spec),
            },
        }
        for spec in TOOLS
        if spec.name in allowed
    ]


def registry_version() -> str:
    payload = [
        {"name": spec.name, "schema": _openai_schema(spec)} for spec in TOOLS
    ]
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()[:16]


def all_tool_names() -> frozenset[str]:
    return frozenset(_TOOLS_BY_NAME)


# 启动自检：中文映射必须覆盖全部工具（C10）
assert set(TOOL_DISPLAY) == set(_TOOLS_BY_NAME), "TOOL_DISPLAY 与注册表不一致"
