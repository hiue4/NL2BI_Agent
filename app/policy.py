"""意图策略：决定本轮允许哪些工具（C12）。

规则集中在这里，提示词里不再重复一份口径。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.tools.registry import all_tool_names

_TREND_MARKERS = ("趋势", "走势", "同比", "环比", "对比去年", "变化趋势", "近半年变化")
_AGG_MARKERS = (
    "平均",
    "均值",
    "均价",
    "合计",
    "总计",
    "总额",
    "最多",
    "最少",
    "排名",
    "柱状图",
    "饼图",
    "占比",
    "比较",
    "对比",
    "各",
)


class Intent(str, Enum):
    detail = "detail"
    aggregate = "aggregate"
    ambiguous = "ambiguous"
    unsupported = "unsupported"


@dataclass(frozen=True)
class PolicyDecision:
    intent: Intent
    allowed_tools: frozenset[str]
    required_tools: frozenset[str]
    note: str


_ALL = all_tool_names()
_AGG_TOOLS = frozenset({"resolve_entity", "analyze_current_data"})


def decide(message: str) -> PolicyDecision:
    text = message.strip()

    if any(marker in text for marker in _TREND_MARKERS):
        return PolicyDecision(
            intent=Intent.unsupported,
            allowed_tools=frozenset(),
            required_tools=frozenset(),
            note="趋势/同比类问题不在支持范围（C6 E_RANGE_UNSUPPORTED）",
        )

    if any(marker in text for marker in _AGG_MARKERS):
        return PolicyDecision(
            intent=Intent.aggregate,
            allowed_tools=_AGG_TOOLS,
            required_tools=frozenset({"analyze_current_data"}),
            note="聚合/比较类问题只能走受治理分析工具，禁用明细工具",
        )

    return PolicyDecision(
        intent=Intent.detail,
        allowed_tools=_ALL,
        required_tools=frozenset(),
        note="明细查询",
    )
