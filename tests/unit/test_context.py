from __future__ import annotations

import json

import pytest

from app.contracts.canonical import normalize_arguments, query_fingerprint, result_hash
from app.llm.base import ModelReply, ToolCallRequest
from app.llm.fake import FakeModel
from app.policy import Intent, PolicyDecision
from app.runtime.context import build_context, truncate_tool_result
from app.runtime.loop import extract_chart_specs, run_turn
from app.tools.impl import ToolContext, run_tool

ARGS = {"dataset": "current_price", "dimension": "category",
        "metric": "price", "aggregation": "avg", "limit": 20}


def test_window_keeps_only_recent_turns() -> None:
    history = []
    for index in range(20):
        history.append({"role": "user", "content": f"q{index}"})
        history.append({"role": "assistant", "content": f"a{index}"})
    messages = build_context(history=history, window_turns=8, max_chars=1000,
                             system_prompt="sys")
    assert messages[0] == {"role": "system", "content": "sys"}
    assert len(messages) == 1 + 8 * 2
    assert messages[1]["content"] == "q12"


def test_truncate_keeps_call_id() -> None:
    payload = json.dumps({"call_id": "call_00000001", "data": ["x" * 2000]})
    truncated = truncate_tool_result(payload, 100)
    assert len(truncated) <= 200
    assert "call_00000001" in truncated
    assert "已截断" in truncated


def _chart_reply(db_path: str, tamper: bool = False) -> tuple[ModelReply, str]:
    """先探一次工具拿到真实证据，再构造引用它的图表回复。"""
    probe = run_tool(ToolContext(db_path=db_path, tenant_id="t_acme"),
                     "analyze_current_data", ARGS)
    digest = result_hash(probe.data) if not tamper else "0" * 64
    chart = {
        "chart_type": "bar",
        "title": "各品类当前均价",
        "dimension": "category",
        "metric": "price",
        "unit": "元",
        "precision": 2,
        "rows": [{"label": row["label"], "value": row["value"]} for row in probe.data],
        "evidence": {
            "call_id": "call_00000001",
            "query_fingerprint": probe.query_fingerprint,
            "result_hash": digest,
        },
    }
    content = f"各品类均价如下：\n\n```chart\n{json.dumps(chart, ensure_ascii=False)}\n```"
    return ModelReply(content=content), probe.query_fingerprint


def test_loop_runs_tool_then_final(db_path: str) -> None:
    reply2, _ = _chart_reply(db_path)
    model = FakeModel([
        ModelReply(tool_calls=[ToolCallRequest(call_id="call_00000001",
                                               name="analyze_current_data",
                                               arguments=ARGS)]),
        reply2,
    ])
    ctx = ToolContext(db_path=db_path, tenant_id="t_acme")
    events: list = []
    result = run_turn(model=model, ctx=ctx, decision=PolicyDecision(
        intent=Intent.aggregate,
        allowed_tools=frozenset({"resolve_entity", "analyze_current_data"}),
        required_tools=frozenset({"analyze_current_data"}),
        note="test",
    ), messages=[{"role": "user", "content": "各品类均价"}], emit=events.append)

    assert result.llm_calls == 2
    assert len(result.charts) == 1
    assert result.dropped_charts == []
    names = [event.name for event in events]
    assert "tool_status" in names and "tool_result" in names and "final" in names
    assert names.index("tool_result") < names.index("chart")


def test_loop_drops_unbound_chart(db_path: str) -> None:
    reply2, _ = _chart_reply(db_path, tamper=True)
    model = FakeModel([
        ModelReply(tool_calls=[ToolCallRequest(call_id="call_00000001",
                                               name="analyze_current_data",
                                               arguments=ARGS)]),
        reply2,
    ])
    result = run_turn(
        model=model,
        ctx=ToolContext(db_path=db_path, tenant_id="t_acme"),
        decision=PolicyDecision(
            intent=Intent.aggregate,
            allowed_tools=frozenset({"analyze_current_data"}),
            required_tools=frozenset(),
            note="test",
        ),
        messages=[{"role": "user", "content": "各品类均价"}],
        emit=lambda event: None,
    )
    assert result.charts == []
    assert result.dropped_charts == ["hash_mismatch"]


def test_loop_stops_on_step_budget(db_path: str) -> None:
    from app.errors import AppError, ErrorCode

    model = FakeModel([
        ModelReply(tool_calls=[ToolCallRequest(call_id="c1", name="query_orders",
                                               arguments={"limit": 1})])
        for _ in range(3)
    ])
    with pytest.raises(AppError) as exc:
        run_turn(
            model=model,
            ctx=ToolContext(db_path=db_path, tenant_id="t_acme"),
            decision=PolicyDecision(intent=Intent.detail, allowed_tools=frozenset({"query_orders"}),
                                    required_tools=frozenset(), note="test"),
            messages=[{"role": "user", "content": "x"}],
            emit=lambda event: None,
            max_llm_steps=2,
        )
    assert exc.value.code is ErrorCode.E_UPSTREAM_FAILED


def test_extract_strips_chart_block() -> None:
    text, charts = extract_chart_specs('回答\n```chart\n{"chart_type":"table","title":"t",'
                                       '"dimension":"d","metric":"m","rows":[]}\n```')
    assert text == "回答"
    assert len(charts) == 1 and charts[0].chart_type == "table"
