"""C7 聚合白名单：非法组合在拼 SQL 之前就被拒绝。

SQL 文本里出现的表名、列名、聚合函数，全部来自本文件的常量映射；
用户/模型提供的值一律走占位符。
"""

from __future__ import annotations

from typing import Any

from app.errors import AppError, ErrorCode
from app.tools.schemas import Aggregation, AnalyzeCurrentDataArgs, Dataset, Dimension, Metric

#: (dataset, metric) → 允许的聚合
ALLOWED_COMBOS: dict[tuple[Dataset, Metric], frozenset[Aggregation]] = {
    (Dataset.current_price, Metric.price): frozenset(
        {Aggregation.avg, Aggregation.min, Aggregation.max, Aggregation.count}
    ),
    (Dataset.orders, Metric.amount): frozenset(
        {Aggregation.sum, Aggregation.avg, Aggregation.min, Aggregation.max}
    ),
    (Dataset.orders, Metric.qty): frozenset({Aggregation.sum, Aggregation.avg}),
    (Dataset.orders, Metric.order_count): frozenset({Aggregation.count}),
}

#: dataset → 允许的维度
DATASET_DIMENSIONS: dict[Dataset, frozenset[Dimension]] = {
    Dataset.current_price: frozenset(
        {Dimension.product, Dimension.category, Dimension.currency}
    ),
    Dataset.orders: frozenset({Dimension.region, Dimension.product, Dimension.month}),
}

_DIMENSION_SQL: dict[tuple[Dataset, Dimension], str] = {
    (Dataset.current_price, Dimension.product): "product_name",
    (Dataset.current_price, Dimension.category): "category",
    (Dataset.current_price, Dimension.currency): "currency",
    (Dataset.orders, Dimension.region): "r.name",
    (Dataset.orders, Dimension.product): "p.name",
    (Dataset.orders, Dimension.month): "substr(o.created_at, 1, 7)",
}

_AGG_SQL: dict[tuple[Dataset, Metric, Aggregation], str] = {
    (Dataset.current_price, Metric.price, Aggregation.avg): "AVG(price_cents) / 100.0",
    (Dataset.current_price, Metric.price, Aggregation.min): "MIN(price_cents) / 100.0",
    (Dataset.current_price, Metric.price, Aggregation.max): "MAX(price_cents) / 100.0",
    (Dataset.current_price, Metric.price, Aggregation.count): "COUNT(*)",
    (Dataset.orders, Metric.amount, Aggregation.sum): "SUM(o.amount_cents) / 100.0",
    (Dataset.orders, Metric.amount, Aggregation.avg): "AVG(o.amount_cents) / 100.0",
    (Dataset.orders, Metric.amount, Aggregation.min): "MIN(o.amount_cents) / 100.0",
    (Dataset.orders, Metric.amount, Aggregation.max): "MAX(o.amount_cents) / 100.0",
    (Dataset.orders, Metric.qty, Aggregation.sum): "SUM(o.qty)",
    (Dataset.orders, Metric.qty, Aggregation.avg): "AVG(o.qty)",
    (Dataset.orders, Metric.order_count, Aggregation.count): "COUNT(*)",
}

_BASE_SQL: dict[Dataset, str] = {
    Dataset.current_price: "FROM v_current_price WHERE tenant_id = ?",
    Dataset.orders: (
        "FROM orders o JOIN products p ON p.id = o.product_id "
        "JOIN regions r ON r.id = o.region_id WHERE o.tenant_id = ?"
    ),
}


def assert_allowed(spec: AnalyzeCurrentDataArgs) -> None:
    """C7：组合必须恰好命白白名单，表外一律 E_ARG_INVALID。"""
    if spec.dimension not in DATASET_DIMENSIONS[spec.dataset]:
        raise AppError(
            ErrorCode.E_ARG_INVALID,
            f"dimension {spec.dimension.value} not allowed for {spec.dataset.value}",
        )
    allowed = ALLOWED_COMBOS.get((spec.dataset, spec.metric))
    if allowed is None or spec.aggregation not in allowed:
        raise AppError(
            ErrorCode.E_ARG_INVALID,
            f"{spec.dataset.value}.{spec.metric.value} does not support {spec.aggregation.value}",
        )


def build_aggregate_sql(
    spec: AnalyzeCurrentDataArgs,
    *,
    tenant_id: str,
) -> tuple[str, list[Any]]:
    assert_allowed(spec)
    dim_sql = _DIMENSION_SQL[(spec.dataset, spec.dimension)]
    agg_sql = _AGG_SQL[(spec.dataset, spec.metric, spec.aggregation)]
    sql = (
        f"SELECT {dim_sql} AS label, {agg_sql} AS value "
        f"{_BASE_SQL[spec.dataset]} "
        "GROUP BY label ORDER BY value DESC, label ASC LIMIT ?"
    )
    return sql, [tenant_id, spec.limit]
