from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app.errors import ErrorCode
from app.query import sqlite as db
from app.tools.impl import ToolContext, run_tool


def test_view_current_only(db_path: str) -> None:
    conn = db.connect_ro(db_path)
    try:
        total = conn.execute("SELECT COUNT(*) AS n FROM v_current_price").fetchone()["n"]
    finally:
        conn.close()
    assert total == 24, "每个商品最多一行当前价：12 商品 × 2 租户"


def test_view_excludes_draft_and_expired(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO products VALUES ('p_999','t_acme','测试品','c_001')"
        )
        conn.execute(
            "INSERT INTO price_versions VALUES "
            "('v_9001','t_acme','p_999',100,'CNY','regular','draft','2020-01-01T00:00:00Z',NULL)"
        )
        conn.execute(
            "INSERT INTO price_versions VALUES "
            "('v_9002','t_acme','p_999',200,'CNY','regular','approved',"
            "'2020-01-01T00:00:00Z','2020-02-01T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    ctx = ToolContext(db_path=db_path, tenant_id="t_acme")
    result = run_tool(ctx, "query_current_price", {"product_id": "p_999"})
    assert result.data == []


def test_view_prefers_promo(db_path: str) -> None:
    conn = db.connect_ro(db_path)
    try:
        row = conn.execute(
            "SELECT product_id, COUNT(*) AS n FROM v_current_price "
            "WHERE tenant_id='t_acme' GROUP BY product_id HAVING n > 1"
        ).fetchone()
        assert row is None, "视图必须每个商品只返回一行"

        prices = conn.execute(
            "SELECT product_name, price_type, price_cents FROM v_current_price "
            "WHERE tenant_id='t_acme' AND price_type='promo' LIMIT 1"
        ).fetchone()
        assert prices is not None, "seed 应至少有一件生效中的大促价"

        name = prices["product_name"]
        regular = conn.execute(
            "SELECT price_cents FROM price_versions pv JOIN products p ON p.id = pv.product_id "
            "WHERE pv.tenant_id='t_acme' AND p.name=? AND pv.price_type='regular' "
            "AND pv.status='approved'", (name,)
        ).fetchone()
        assert regular is not None and prices["price_cents"] < regular["price_cents"]
    finally:
        conn.close()


def test_tenant_isolation(db_path: str) -> None:
    acme = run_tool(ToolContext(db_path=db_path, tenant_id="t_acme"), "analyze_current_data",
                    {"dataset": "orders", "dimension": "region", "metric": "order_count",
                     "aggregation": "count"})
    globex = run_tool(ToolContext(db_path=db_path, tenant_id="t_globex"), "analyze_current_data",
                      {"dataset": "orders", "dimension": "region", "metric": "order_count",
                       "aggregation": "count"})
    acme_total = sum(row["value"] for row in acme.data)
    assert acme_total == 200, "每个租户 200 条订单"
    assert sum(row["value"] for row in globex.data) == 200


def test_stale_snapshot_fails_closed(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        stale = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute("UPDATE snapshot_meta SET refreshed_at = ? WHERE id = 1", (stale,))
        conn.commit()
    finally:
        conn.close()

    result = run_tool(ToolContext(db_path=db_path, tenant_id="t_acme"),
                      "query_current_price", {"limit": 5})
    assert result.error_code == ErrorCode.E_SNAPSHOT_STALE.value
    assert result.data == []


def test_fingerprint_stable_call_id_unique(db_path: str) -> None:
    ctx = ToolContext(db_path=db_path, tenant_id="t_acme")
    first = run_tool(ctx, "query_orders", {"limit": 5})
    second = run_tool(ctx, "query_orders", {"limit": 5})
    assert first.query_fingerprint == second.query_fingerprint
    assert first.call_id != second.call_id
    assert first.result_hash == second.result_hash
    assert first.complete is False and second.complete is False


def test_resolve_entity_outcomes(db_path: str) -> None:
    ctx = ToolContext(db_path=db_path, tenant_id="t_acme")
    none = run_tool(ctx, "resolve_entity", {"keyword": "不存在的商品", "entity_type": "product"})
    assert none.error_code == ErrorCode.E_ENTITY_NOT_FOUND.value

    some = run_tool(ctx, "resolve_entity", {"keyword": "数码", "entity_type": "product"})
    assert some.error_code == ErrorCode.E_ENTITY_AMBIGUOUS.value
    assert len(some.data) > 1


def test_date_span_limit(db_path: str) -> None:
    ctx = ToolContext(db_path=db_path, tenant_id="t_acme")
    result = run_tool(ctx, "query_orders",
                      {"date_from": "2026-01-01", "date_to": "2026-06-30", "limit": 5})
    assert result.error_code == ErrorCode.E_RANGE_UNSUPPORTED.value


@pytest.mark.parametrize("tool,args", [
    ("query_current_price", {"limit": 0}),
    ("query_orders", {"date_from": "2026/01/01"}),
    ("analyze_current_data", {"dataset": "orders", "dimension": "region",
                              "metric": "price", "aggregation": "avg"}),
])
def test_invalid_args_return_tool_error(db_path: str, tool: str, args: dict) -> None:
    result = run_tool(ToolContext(db_path=db_path, tenant_id="t_acme"), tool, args)
    assert result.error_code == ErrorCode.E_ARG_INVALID.value
    assert result.user_message
