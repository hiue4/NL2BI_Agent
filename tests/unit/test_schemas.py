from __future__ import annotations

import pytest

from app.config import Settings, get_settings
from app.errors import AppError, ErrorCode
from app.llm.base import ModelReply, ToolCallRequest
from app.llm.fake import FakeModel
from app.llm.openai_compat import OpenAICompatModel
from app.contracts.canonical import normalize_arguments


def test_config_defaults() -> None:
    settings = Settings()
    assert settings.db_path == "data/nl2bi.db"
    assert settings.max_llm_steps == 6
    assert settings.snapshot_max_age_hours == 24
    assert settings.history_window_turns == 8
    assert settings.tool_result_max_chars == 4000


def test_tenant_id_not_accepted() -> None:
    with pytest.raises(AppError) as exc:
        normalize_arguments("query_orders", {"tenant_id": "t_globex"})
    assert exc.value.code is ErrorCode.E_ARG_INVALID


def test_sql_and_table_params_rejected() -> None:
    for key in ("sql", "table_name"):
        with pytest.raises(AppError):
            normalize_arguments("analyze_current_data", {key: "select 1"})


def test_enum_and_bounds_enforced() -> None:
    with pytest.raises(AppError):
        normalize_arguments("analyze_current_data", {
            "dataset": "users", "dimension": "region", "metric": "amount", "aggregation": "sum",
        })
    with pytest.raises(AppError):
        normalize_arguments("query_orders", {"limit": 500})


def test_fake_model_scripted() -> None:
    model = FakeModel([ModelReply(content="一"), ModelReply(content="二")])
    assert model.complete([], []).content == "一"
    assert model.complete([], []).content == "二"
    with pytest.raises(AppError) as exc:
        model.complete([], [])
    assert exc.value.code is ErrorCode.E_UPSTREAM_FAILED


def test_fake_model_returns_tool_calls() -> None:
    reply = ModelReply(tool_calls=[ToolCallRequest(call_id="c1", name="query_orders", arguments={"limit": 5})])
    model = FakeModel([reply])
    assert model.complete([], []).tool_calls[0].name == "query_orders"


def test_adapter_requires_key() -> None:
    model = OpenAICompatModel(base_url="https://example.invalid/v1", api_key="", model="x")
    with pytest.raises(AppError) as exc:
        model.complete([{"role": "user", "content": "hi"}], [])
    assert "llm_api_key" in exc.value.detail


def test_env_override() -> None:
    import os

    os.environ["MAX_LLM_STEPS"] = "3"
    try:
        assert get_settings().max_llm_steps == 3
    finally:
        del os.environ["MAX_LLM_STEPS"]
