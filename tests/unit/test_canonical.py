from __future__ import annotations

from app.contracts.canonical import (
    canonical_json,
    format_money,
    new_call_id,
    normalize_arguments,
    query_fingerprint,
    result_hash,
)
from app.errors import AppError, ErrorCode


def test_fingerprint_stable_across_key_order() -> None:
    a = normalize_arguments("analyze_current_data", {
        "dataset": "orders", "dimension": "region", "metric": "amount",
        "aggregation": "sum", "limit": 10,
    })
    b = normalize_arguments("analyze_current_data", {
        "limit": 10, "aggregation": "sum", "metric": "amount",
        "dimension": "region", "dataset": "orders",
    })
    assert canonical_json(a) == canonical_json(b)
    assert query_fingerprint("analyze_current_data", a) == query_fingerprint(
        "analyze_current_data", b
    )


def test_fingerprint_depends_on_tool_name() -> None:
    args = {"limit": 10}
    assert query_fingerprint("query_orders", args) != query_fingerprint("query_current_price", args)


def test_fingerprint_is_64_hex() -> None:
    fingerprint = query_fingerprint("query_orders", {"limit": 5})
    assert len(fingerprint) == 64
    assert all(char in "0123456789abcdef" for char in fingerprint)


def test_result_hash_order_insensitive() -> None:
    rows = [{"label": "华东", "value": 1}, {"label": "华南", "value": 2}]
    assert result_hash(rows) == result_hash(list(reversed(rows)))
    assert result_hash([]) == result_hash([])
    assert result_hash([]) != result_hash(rows)


def test_result_hash_changes_with_value() -> None:
    assert result_hash([{"label": "a", "value": 1}]) != result_hash([{"label": "a", "value": 2}])


def test_money_format_round_half_up() -> None:
    assert format_money(1234) == "12.34"
    assert format_money(0) == "0.00"
    assert format_money(125, precision=1) == "1.3"
    assert format_money(124, precision=1) == "1.2"


def test_call_id_format_and_uniqueness() -> None:
    assert new_call_id(1) == "call_00000001"
    assert new_call_id(255) == "call_000000ff"


def test_unknown_tool_rejected() -> None:
    try:
        normalize_arguments("drop_tables", {})
    except AppError as exc:
        assert exc.code is ErrorCode.E_ARG_INVALID
    else:  # pragma: no cover
        raise AssertionError("未知工具必须被拒绝")
