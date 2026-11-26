from __future__ import annotations

from app.policy import Intent, decide
from app.prompts import SYSTEM_PROMPT


def test_aggregate_intent_hides_detail_tools() -> None:
    decision = decide("华东各品类当前在售均价用柱状图展示")
    assert decision.intent is Intent.aggregate
    assert "query_orders" not in decision.allowed_tools
    assert "query_current_price" not in decision.allowed_tools
    assert decision.required_tools == {"analyze_current_data"}


def test_recent_window_is_allowed_as_detail() -> None:
    decision = decide("最近 7 天订单量")
    assert decision.intent is Intent.detail
    assert "query_orders" in decision.allowed_tools


def test_trend_is_unsupported() -> None:
    for message in ("近半年价格走势", "和去年同比怎么样", "看一下环比变化"):
        assert decide(message).intent is Intent.unsupported, message
    assert decide("近半年价格走势").allowed_tools == frozenset()


def test_plain_detail_intent() -> None:
    decision = decide("耳机现在多少钱")
    assert decision.intent is Intent.detail
    assert "query_current_price" in decision.allowed_tools


def test_prompt_contains_boundaries() -> None:
    assert "complete=false" in SYSTEM_PROMPT
    assert "不得使用" in SYSTEM_PROMPT
    assert "SQL" in SYSTEM_PROMPT
    assert "```chart" in SYSTEM_PROMPT
    assert "原样复制" in SYSTEM_PROMPT


def test_allowed_tools_are_registered() -> None:
    from app.tools.registry import all_tool_names

    for message in ("耳机多少钱", "各品类均价柱状图"):
        assert decide(message).allowed_tools <= all_tool_names()
