from __future__ import annotations

import itertools

import pytest

from app.errors import AppError, ErrorCode
from app.query import sqlite as db
from app.query.whitelist import (
    ALLOWED_COMBOS,
    DATASET_DIMENSIONS,
    assert_allowed,
    build_aggregate_sql,
)
from app.tools.schemas import (
    Aggregation,
    AnalyzeCurrentDataArgs,
    Dataset,
    Dimension,
    Metric,
)


def test_every_combination_allowed_or_rejected() -> None:
    checked = 0
    for dataset, dimension, metric, aggregation in itertools.product(
        Dataset, Dimension, Metric, Aggregation
    ):
        spec = AnalyzeCurrentDataArgs(
            dataset=dataset, dimension=dimension, metric=metric, aggregation=aggregation
        )
        should_pass = (
            dimension in DATASET_DIMENSIONS[dataset]
            and aggregation in ALLOWED_COMBOS.get((dataset, metric), frozenset())
        )
        try:
            assert_allowed(spec)
        except AppError as exc:
            assert exc.code is ErrorCode.E_ARG_INVALID
            assert not should_pass, f"应放行却被拒: {dataset}/{dimension}/{metric}/{aggregation}"
        else:
            assert should_pass, f"应拒绝却放行: {dataset}/{dimension}/{metric}/{aggregation}"
        checked += 1
    assert checked == len(Dataset) * len(Dimension) * len(Metric) * len(Aggregation)


def test_tenant_is_first_param() -> None:
    spec = AnalyzeCurrentDataArgs(
        dataset=Dataset.orders, dimension=Dimension.region,
        metric=Metric.amount, aggregation=Aggregation.sum,
    )
    sql, params = build_aggregate_sql(spec, tenant_id="t_acme")
    assert params[0] == "t_acme"
    assert "?" in sql and "o.tenant_id = ?" in sql


def test_reject_orders_price_combo() -> None:
    with pytest.raises(AppError):
        assert_allowed(
            AnalyzeCurrentDataArgs(
                dataset=Dataset.orders, dimension=Dimension.region,
                metric=Metric.price, aggregation=Aggregation.avg,
            )
        )


def test_complete_flag_boundary(db_path: str) -> None:
    conn = db.connect_ro(db_path)
    try:
        rows, complete = db.fetch_current_price(
            conn, tenant_id="t_acme", product_id=None, category_id=None, limit=1
        )
        assert len(rows) == 1
        assert complete is False, "返回行数等于 limit 时必须标记不完整"

        rows_all, complete_all = db.fetch_current_price(
            conn, tenant_id="t_acme", product_id=None, category_id=None, limit=200
        )
        assert complete_all is True
    finally:
        conn.close()


def test_aggregate_rows_have_label_value(db_path: str) -> None:
    from app.tools.impl import ToolContext, run_tool

    ctx = ToolContext(db_path=db_path, tenant_id="t_acme")
    result = run_tool(ctx, "analyze_current_data", {
        "dataset": "current_price", "dimension": "category",
        "metric": "price", "aggregation": "avg", "limit": 20,
    })
    assert result.error_code is None
    assert result.data
    assert all({"label", "value"} <= set(row) for row in result.data)
