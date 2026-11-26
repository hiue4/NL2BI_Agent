"""四个只读工具的实现：入参校验 → 查询 → 证据包装（C1/C2/C4/C5/C6）。"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from itertools import count
from typing import Any

from app.contracts.canonical import (
    new_call_id,
    normalize_arguments,
    query_fingerprint,
    result_hash,
)
from app.errors import AppError, ErrorCode, to_tool_error
from app.query import sqlite as db
from app.query.whitelist import build_aggregate_sql
from app.tools.schemas import AnalyzeCurrentDataArgs, ToolResult


@dataclass(frozen=True)
class ToolContext:
    db_path: str
    tenant_id: str
    seq: count = field(default_factory=lambda: count(1))
    max_age_hours: int = 24


def _empty_result(
    *,
    call_id: str,
    tool: str,
    args: dict[str, Any],
    fingerprint: str,
    snapshot: str,
    exc: AppError,
) -> ToolResult:
    error = to_tool_error(exc)
    return ToolResult(
        call_id=call_id,
        tool=tool,
        args_normalized=args,
        query_fingerprint=fingerprint,
        result_hash=result_hash([]),
        snapshot_version=snapshot,
        row_count=0,
        complete=True,
        data=[],
        error_code=error["error_code"],
        user_message=error["user_message"],
    )


def _dispatch(
    conn: sqlite3.Connection, ctx: ToolContext, tool: str, args: dict[str, Any]
) -> tuple[list[dict[str, Any]], bool, AppError | None]:
    if tool == "resolve_entity":
        candidates = db.resolve_entity(
            conn, tenant_id=ctx.tenant_id, keyword=args["keyword"], entity_type=args["entity_type"]
        )
        data = [{"label": c["name"], "value": c["id"], **c} for c in candidates]
        if not candidates:
            return data, True, AppError(ErrorCode.E_ENTITY_NOT_FOUND)
        if len(candidates) > 1:
            return data, True, AppError(ErrorCode.E_ENTITY_AMBIGUOUS)
        return data, True, None

    if tool == "query_current_price":
        rows, complete = db.fetch_current_price(
            conn,
            tenant_id=ctx.tenant_id,
            product_id=args.get("product_id"),
            category_id=args.get("category_id"),
            limit=args["limit"],
        )
        return rows, complete, None

    if tool == "query_orders":
        rows, complete = db.fetch_orders(
            conn,
            tenant_id=ctx.tenant_id,
            product_id=args.get("product_id"),
            region_id=args.get("region_id"),
            date_from=args.get("date_from"),
            date_to=args.get("date_to"),
            limit=args["limit"],
        )
        return rows, complete, None

    if tool == "analyze_current_data":
        spec = AnalyzeCurrentDataArgs.model_validate(args)
        sql, params = build_aggregate_sql(spec, tenant_id=ctx.tenant_id)
        raw_rows = conn.execute(sql, params).fetchall()
        data = [
            {
                "label": str(row["label"]),
                "value": int(row["value"]) if float(row["value"]).is_integer() else round(float(row["value"]), 2),
            }
            for row in raw_rows
        ]
        return data, len(data) < args["limit"], None

    raise AppError(ErrorCode.E_ARG_INVALID, f"unknown tool: {tool}")


def run_tool(ctx: ToolContext, tool: str, raw_args: dict[str, Any]) -> ToolResult:
    call_id = new_call_id(next(ctx.seq))
    snapshot = ""
    normalized: dict[str, Any] = {}
    fingerprint = ""

    try:
        normalized = normalize_arguments(tool, raw_args)
        fingerprint = query_fingerprint(tool, normalized)
        conn = db.connect_ro(ctx.db_path)
        try:
            snapshot = db.assert_snapshot_fresh(conn, max_age_hours=ctx.max_age_hours)
            data, complete, tool_error = _dispatch(conn, ctx, tool, normalized)
        finally:
            conn.close()
    except AppError as exc:
        return _empty_result(
            call_id=call_id,
            tool=tool,
            args=normalized,
            fingerprint=fingerprint,
            snapshot=snapshot,
            exc=exc,
        )

    return ToolResult(
        call_id=call_id,
        tool=tool,
        args_normalized=normalized,
        query_fingerprint=fingerprint,
        result_hash=result_hash(data),
        snapshot_version=snapshot or "unknown",
        row_count=len(data),
        complete=complete,
        data=data,
        error_code=tool_error.code.value if tool_error else None,
        user_message=tool_error.user_message if tool_error else None,
    )
