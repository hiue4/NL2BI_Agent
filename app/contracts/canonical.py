"""C1 参数规范化与查询指纹 / C2 结果哈希 / C3 金额展示。

工具层与证据层必须共用这一份实现：任何一侧改动都会让历史指纹失效，
因此 `tests/unit/test_canonical.py` 是这套规则的守护测试。
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Mapping, Sequence

from app.errors import AppError, ErrorCode


def canonical_json(obj: Any) -> str:
    """稳定序列化：键序固定、无多余空格、保留中文。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _normalize_scalar(value: Any) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value.strip())
    return value


def normalize_arguments(tool: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    """按工具入参模型做白名单剔字段 + 归一化，返回可哈希的 dict。"""
    from app.tools.schemas import TOOL_ARG_MODELS

    model = TOOL_ARG_MODELS.get(tool)
    if model is None:
        raise AppError(ErrorCode.E_ARG_INVALID, f"unknown tool: {tool}")
    try:
        parsed = model.model_validate(dict(raw))
    except Exception as exc:  # pydantic.ValidationError 不直接暴露给调用方
        raise AppError(ErrorCode.E_ARG_INVALID, f"{tool}: {exc}") from exc

    dumped = parsed.model_dump(mode="json", exclude_none=True)
    return {key: _normalize_scalar(value) for key, value in dumped.items()}


def query_fingerprint(tool: str, normalized_args: Mapping[str, Any]) -> str:
    """sha256(工具名 + '\\n' + 规范化参数)，64 位小写 hex。"""
    payload = f"{tool}\n{canonical_json(dict(normalized_args))}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _row_sort_key(row: Mapping[str, Any]) -> str:
    for key in ("label", "id", "product_id", "region_id"):
        value = row.get(key)
        if value is not None:
            return str(value)
    return canonical_json(dict(row))


def result_hash(rows: Sequence[Mapping[str, Any]]) -> str:
    """对结果行做稳定哈希：与行顺序无关，空列表也有稳定值。"""
    ordered = sorted((dict(row) for row in rows), key=_row_sort_key)
    return hashlib.sha256(canonical_json(ordered).encode("utf-8")).hexdigest()


def new_call_id(seq: int) -> str:
    return f"call_{seq:08x}"


def format_money(cents: int, precision: int = 2) -> str:
    """整数分 → 两位小数字符串（C3：ROUND_HALF_UP）。"""
    quantum = Decimal(1).scaleb(-precision)
    value = (Decimal(int(cents)) / Decimal(100)).quantize(quantum, rounding=ROUND_HALF_UP)
    return f"{value:.{precision}f}"
