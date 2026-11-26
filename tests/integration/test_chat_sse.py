from __future__ import annotations

import json
import re

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.base import ModelReply, ToolCallRequest
from app.llm.fake import FakeModel
from app.main import create_app
from app.tools.impl import ToolContext, run_tool

ARGS = {"dataset": "current_price", "dimension": "category",
        "metric": "price", "aggregation": "avg", "limit": 20}


def _client(db_path: str, model=None) -> TestClient:
    settings = Settings(db_path=db_path, max_llm_steps=4)
    return TestClient(create_app(model=model, settings=settings))


def _event_names(body: str) -> list[str]:
    return re.findall(r"^event: (\w+)$", body, re.MULTILINE)


def _chart_model(db_path: str) -> FakeModel:
    probe = run_tool(ToolContext(db_path=db_path, tenant_id="t_acme"),
                     "analyze_current_data", ARGS)
    chart = {
        "chart_type": "bar", "title": "各品类当前均价", "dimension": "category",
        "metric": "price", "unit": "元", "precision": 2,
        "rows": [{"label": row["label"], "value": row["value"]} for row in probe.data],
        "evidence": {"call_id": "call_00000001",
                     "query_fingerprint": probe.query_fingerprint,
                     "result_hash": probe.result_hash},
    }
    final = ModelReply(content="各品类均价如下。\n\n```chart\n"
                               + json.dumps(chart, ensure_ascii=False) + "\n```")
    return FakeModel([
        ModelReply(tool_calls=[ToolCallRequest(call_id="call_00000001",
                                               name="analyze_current_data",
                                               arguments=ARGS)]),
        final,
    ])


def test_missing_tenant_header_is_401(db_path: str) -> None:
    client = _client(db_path)
    response = client.post("/api/chat", json={"session_id": "s1", "message": "耳机多少钱"})
    assert response.status_code == 401
    assert response.json()["code"] == "E_UNAUTHENTICATED"


def test_invalid_tenant_prefix_is_403(db_path: str) -> None:
    client = _client(db_path)
    response = client.post("/api/chat", json={"session_id": "s1", "message": "耳机多少钱"},
                           headers={"X-Tenant-Id": "acme"})
    assert response.status_code == 403
    assert response.json()["code"] == "E_TENANT_FORBIDDEN"


def test_health(db_path: str) -> None:
    client = _client(db_path)
    body = client.get("/health").json()
    assert body == {"status": "ok", "version": "0.1.0"}


def test_unsupported_intent_short_circuits(db_path: str) -> None:
    client = _client(db_path)
    response = client.post("/api/chat", json={"session_id": "s1", "message": "近半年价格走势"},
                           headers={"X-Tenant-Id": "t_acme"})
    names = _event_names(response.text)
    assert names[0] == "meta" and names[-1] == "done"
    assert "final" in names
    assert "tool_status" not in names
    assert "趋势" in response.text


def test_event_order_and_names(db_path: str) -> None:
    client = _client(db_path, model=_chart_model(db_path))
    response = client.post("/api/chat",
                           json={"session_id": "s1", "message": "各品类当前均价用柱状图"},
                           headers={"X-Tenant-Id": "t_acme"})
    assert response.headers["content-type"].startswith("text/event-stream")
    names = _event_names(response.text)
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert names.count("final") == 1
    assert names.index("tool_result") < names.index("chart") < names.index("final")
    assert set(names) <= {"meta", "tool_status", "tool_result", "text_delta",
                          "chart", "final", "error", "done"}


def test_chart_event_carries_evidence(db_path: str) -> None:
    client = _client(db_path, model=_chart_model(db_path))
    response = client.post("/api/chat",
                           json={"session_id": "s1", "message": "各品类当前均价用柱状图"},
                           headers={"X-Tenant-Id": "t_acme"})
    chart_lines = [line for line in response.text.splitlines() if line.startswith("data: ")
                   and '"chart_type"' in line]
    assert len(chart_lines) == 1
    payload = json.loads(chart_lines[0][len("data: "):])
    assert payload["evidence"]["call_id"].startswith("call_")
    assert len(payload["evidence"]["result_hash"]) == 64


def test_model_failure_emits_error(db_path: str) -> None:
    client = _client(db_path, model=FakeModel([]))
    response = client.post("/api/chat", json={"session_id": "s1", "message": "耳机多少钱"},
                           headers={"X-Tenant-Id": "t_acme"})
    names = _event_names(response.text)
    assert names[-1] == "error"
    assert "done" not in names
