from __future__ import annotations

from app.llm.base import ModelReply, ToolCallRequest
from app.llm.fake import FakeModel
from app.policy import Intent, PolicyDecision
from app.runtime.loop import run_turn
from app.tools.impl import ToolContext


def test_tool_call_id_uses_model_id(db_path: str) -> None:
    """回归：tool 消息的 tool_call_id 必须是模型给的 id，而不是服务端 call_id。

    真实 DeepSeek 会因二者不一致返回 400；FakeModel 不校验，所以这里显式断言。
    """
    model = FakeModel([
        ModelReply(tool_calls=[ToolCallRequest(call_id="deepseek_abc123",
                                               name="query_orders",
                                               arguments={"limit": 1})]),
        ModelReply(content="查完了。"),
    ])
    run_turn(
        model=model,
        ctx=ToolContext(db_path=db_path, tenant_id="t_acme"),
        decision=PolicyDecision(
            intent=Intent.detail,
            allowed_tools=frozenset({"query_orders"}),
            required_tools=frozenset(),
            note="test",
        ),
        messages=[{"role": "user", "content": "最近订单"}],
        emit=lambda event: None,
    )

    second_call_messages = model.calls[1]["messages"]
    assistant = [m for m in second_call_messages if m.get("role") == "assistant"][-1]
    tool = [m for m in second_call_messages if m.get("role") == "tool"][-1]

    assert assistant["tool_calls"][0]["id"] == "deepseek_abc123"
    assert tool["tool_call_id"] == "deepseek_abc123"
    assert tool["tool_call_id"] == assistant["tool_calls"][0]["id"]
