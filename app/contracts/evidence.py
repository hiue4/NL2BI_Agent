"""C9 证据绑定：ChartSpec 必须绑定本轮某次真实工具调用。

校验四条件（第 4 条需要结果行，只有服务端能验）：
  1. call_id 属于本轮已完成的调用
  2. query_fingerprint 与该调用一致
  3. result_hash 与该调用结果一致
  4. rows 的 label 集合是该调用返回维度取值的子集
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from app.tools.schemas import ChartSpec


@dataclass(frozen=True)
class BindingResult:
    ok: bool
    reason: str = ""


def _label(value: Any) -> str:
    return str(value)


def verify_chart_spec(
    spec: ChartSpec,
    results: Mapping[str, Any],
) -> BindingResult:
    """results: call_id -> ToolResult（服务端）或等价 dict（前端）。"""
    evidence = spec.evidence
    if evidence is None:
        return BindingResult(False, "missing_evidence")

    result = results.get(evidence.call_id)
    if result is None:
        return BindingResult(False, "call_not_found")

    fingerprint = getattr(result, "query_fingerprint", None)
    if fingerprint is None and isinstance(result, Mapping):
        fingerprint = result.get("query_fingerprint")
    if fingerprint != evidence.query_fingerprint:
        return BindingResult(False, "fingerprint_mismatch")

    digest = getattr(result, "result_hash", None)
    if digest is None and isinstance(result, Mapping):
        digest = result.get("result_hash")
    if digest != evidence.result_hash:
        return BindingResult(False, "hash_mismatch")

    rows = getattr(result, "data", None)
    if rows is None and isinstance(result, Mapping):
        rows = result.get("data")
    if rows is not None:
        allowed = {_label(row.get("label", row.get("value"))) for row in rows}
        labels = {_label(row.get("label")) for row in spec.rows}
        if not labels.issubset(allowed):
            return BindingResult(False, "label_not_in_result")

    return BindingResult(True, "ok")
