"""错误类型与错误码（C6）。

一码一义：新增错误码必须同时更新 `docs` 中的映射与 `tests/unit/test_errors.py`。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from fastapi.responses import JSONResponse


class ErrorCode(str, Enum):
    E_ARG_INVALID = "E_ARG_INVALID"
    E_UNAUTHENTICATED = "E_UNAUTHENTICATED"
    E_TENANT_FORBIDDEN = "E_TENANT_FORBIDDEN"
    E_ENTITY_AMBIGUOUS = "E_ENTITY_AMBIGUOUS"
    E_ENTITY_NOT_FOUND = "E_ENTITY_NOT_FOUND"
    E_RANGE_UNSUPPORTED = "E_RANGE_UNSUPPORTED"
    E_SNAPSHOT_STALE = "E_SNAPSHOT_STALE"
    E_UPSTREAM_FAILED = "E_UPSTREAM_FAILED"


@dataclass(frozen=True)
class ErrorSpec:
    http_status: int
    user_message: str


#: 每个错误码只允许一条含义（C6）
ERROR_SPECS: dict[ErrorCode, ErrorSpec] = {
    ErrorCode.E_ARG_INVALID: ErrorSpec(422, "这个查询条件我还不支持，可以换个说法吗"),
    ErrorCode.E_UNAUTHENTICATED: ErrorSpec(401, "请重新登录后再试"),
    ErrorCode.E_TENANT_FORBIDDEN: ErrorSpec(403, "你没有查询该范围数据的权限"),
    ErrorCode.E_ENTITY_AMBIGUOUS: ErrorSpec(200, "找到多个匹配项，你指的是哪一个"),
    ErrorCode.E_ENTITY_NOT_FOUND: ErrorSpec(200, "没有找到对应的商品或区域"),
    ErrorCode.E_RANGE_UNSUPPORTED: ErrorSpec(200, "目前支持查询一段时间的明细，趋势分析还不支持"),
    ErrorCode.E_SNAPSHOT_STALE: ErrorSpec(503, "数据正在更新，请稍后再试"),
    ErrorCode.E_UPSTREAM_FAILED: ErrorSpec(502, "服务暂时不可用，请稍后再试"),
}

#: 工具级错误：通过 ToolResult.error_code 回写模型，SSE 不中断
TOOL_LEVEL_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.E_ARG_INVALID,
        ErrorCode.E_ENTITY_AMBIGUOUS,
        ErrorCode.E_ENTITY_NOT_FOUND,
        ErrorCode.E_RANGE_UNSUPPORTED,
    }
)


class AppError(Exception):
    """携带错误码与用户文案的受控异常。"""

    def __init__(self, code: ErrorCode, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        spec = ERROR_SPECS[code]
        self.http_status = spec.http_status
        self.user_message = spec.user_message
        super().__init__(f"{code.value}: {detail or self.user_message}")


def to_tool_error(exc: AppError) -> dict[str, str]:
    """工具层错误的返回结构（不抛给 HTTP 层）。"""
    return {"error_code": exc.code.value, "user_message": exc.user_message}


def to_http_error(exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content={"code": exc.code.value, "message": exc.user_message},
    )
