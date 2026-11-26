"""只读查询层（C4 / C5）。

所有读路径都经过这里：租户固定为第一个参数、SQL 全部参数化、
快照新鲜度在查询前统一校验。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.errors import AppError, ErrorCode

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MAX_WINDOW_DAYS = 90


def connect_ro(db_path: str) -> sqlite3.Connection:
    path = Path(db_path)
    if not path.exists():
        raise AppError(ErrorCode.E_UPSTREAM_FAILED, f"database not found: {db_path}")
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _parse_utc(value: str) -> datetime:
    return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=timezone.utc)


def assert_snapshot_fresh(
    conn: sqlite3.Connection,
    *,
    max_age_hours: int,
    now: datetime | None = None,
) -> str:
    """返回快照时间；超龄直接失败关闭（C4）。"""
    row = conn.execute("SELECT refreshed_at FROM snapshot_meta WHERE id = 1").fetchone()
    if row is None:
        raise AppError(ErrorCode.E_SNAPSHOT_STALE, "snapshot_meta is empty")
    refreshed_at = str(row["refreshed_at"])
    current = now or datetime.now(timezone.utc)
    if current - _parse_utc(refreshed_at) > timedelta(hours=max_age_hours):
        raise AppError(ErrorCode.E_SNAPSHOT_STALE, f"refreshed_at={refreshed_at}")
    return refreshed_at


def resolve_entity(
    conn: sqlite3.Connection,
    *,
    tenant_id: str,
    keyword: str,
    entity_type: str,
) -> list[dict[str, str]]:
    table = {"product": "products", "region": "regions", "category": "categories"}[entity_type]
    rows = conn.execute(
        f"SELECT id, name FROM {table} WHERE tenant_id = ? AND name LIKE ? ORDER BY name LIMIT 10",
        (tenant_id, f"%{keyword}%"),
    ).fetchall()
    return [{"id": str(r["id"]), "name": str(r["name"])} for r in rows]


def fetch_current_price(
    conn: sqlite3.Connection,
    *,
    tenant_id: str,
    product_id: str | None,
    category_id: str | None,
    limit: int,
) -> tuple[list[dict[str, Any]], bool]:
    clauses = ["tenant_id = ?"]
    params: list[Any] = [tenant_id]
    if product_id:
        clauses.append("product_id = ?")
        params.append(product_id)
    if category_id:
        clauses.append("category_id = ?")
        params.append(category_id)
    sql = (
        "SELECT version_id, product_id, product_name, category, price_cents, currency, price_type "
        f"FROM v_current_price WHERE {' AND '.join(clauses)} "
        "ORDER BY product_name LIMIT ?"
    )
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    complete = len(rows) <= limit
    data = [
        {
            "label": str(r["product_name"]),
            "value": round(int(r["price_cents"]) / 100, 2),
            "product_id": str(r["product_id"]),
            "category": str(r["category"]),
            "currency": str(r["currency"]),
            "price_type": str(r["price_type"]),
            "version_id": str(r["version_id"]),
        }
        for r in rows[:limit]
    ]
    return data, complete


def fetch_orders(
    conn: sqlite3.Connection,
    *,
    tenant_id: str,
    product_id: str | None,
    region_id: str | None,
    date_from: str | None,
    date_to: str | None,
    limit: int,
) -> tuple[list[dict[str, Any]], bool]:
    if date_from and date_to:
        span = datetime.strptime(date_to, "%Y-%m-%d") - datetime.strptime(date_from, "%Y-%m-%d")
        if span.days > MAX_WINDOW_DAYS:
            raise AppError(
                ErrorCode.E_RANGE_UNSUPPORTED,
                f"date span {span.days} days exceeds {MAX_WINDOW_DAYS}",
            )

    clauses = ["o.tenant_id = ?"]
    params: list[Any] = [tenant_id]
    if product_id:
        clauses.append("o.product_id = ?")
        params.append(product_id)
    if region_id:
        clauses.append("o.region_id = ?")
        params.append(region_id)
    if date_from:
        clauses.append("o.created_at >= ?")
        params.append(f"{date_from}T00:00:00Z")
    if date_to:
        clauses.append("o.created_at <= ?")
        params.append(f"{date_to}T23:59:59Z")

    sql = (
        "SELECT o.id, o.product_id, o.region_id, o.qty, o.amount_cents, o.created_at, r.name AS region_name "
        "FROM orders o JOIN regions r ON r.id = o.region_id "
        f"WHERE {' AND '.join(clauses)} ORDER BY o.created_at DESC LIMIT ?"
    )
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    complete = len(rows) <= limit
    data = [
        {
            "label": str(r["id"]),
            "value": round(int(r["amount_cents"]) / 100, 2),
            "product_id": str(r["product_id"]),
            "region_id": str(r["region_id"]),
            "region": str(r["region_name"]),
            "qty": int(r["qty"]),
            "created_at": str(r["created_at"]),
        }
        for r in rows[:limit]
    ]
    return data, complete
