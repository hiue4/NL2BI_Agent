from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.contracts.canonical import query_fingerprint, result_hash
from app.contracts.evidence import verify_chart_spec
from app.tools.schemas import ChartEvidence, ChartSpec, ToolResult

BAD_DIR = Path(__file__).resolve().parents[2] / "eval" / "cases" / "bad"

ARGS = {"dataset": "current_price", "dimension": "category", "metric": "price",
        "aggregation": "avg", "limit": 20}
DATA = [{"label": "家居", "value": 120.5}, {"label": "数码", "value": 340.0}]


def make_result() -> ToolResult:
    return ToolResult(
        call_id="call_00000001",
        tool="analyze_current_data",
        args_normalized=ARGS,
        query_fingerprint=query_fingerprint("analyze_current_data", ARGS),
        result_hash=result_hash(DATA),
        snapshot_version="2026-11-25T00:00:00Z",
        row_count=len(DATA),
        complete=True,
        data=DATA,
    )


def make_spec(result: ToolResult, **overrides: object) -> ChartSpec:
    payload = {
        "chart_type": "bar",
        "title": "各品类当前均价",
        "dimension": "category",
        "metric": "price",
        "unit": "元",
        "precision": 2,
        "rows": [{"label": row["label"], "value": row["value"]} for row in DATA],
        "evidence": {
            "call_id": result.call_id,
            "query_fingerprint": result.query_fingerprint,
            "result_hash": result.result_hash,
        },
    }
    payload.update(overrides)
    return ChartSpec.model_validate(payload)


def test_accepts_correctly_bound_chart() -> None:
    result = make_result()
    assert verify_chart_spec(make_spec(result), {result.call_id: result}).ok


def test_rejects_missing_evidence() -> None:
    result = make_result()
    spec = make_spec(result)
    spec = spec.model_copy(update={"evidence": None})
    outcome = verify_chart_spec(spec, {result.call_id: result})
    assert not outcome.ok and outcome.reason == "missing_evidence"


def test_rejects_unknown_call() -> None:
    result = make_result()
    spec = make_spec(result)
    spec = spec.model_copy(
        update={"evidence": ChartEvidence(call_id="call_00000099",
                                          query_fingerprint=result.query_fingerprint,
                                          result_hash=result.result_hash)}
    )
    outcome = verify_chart_spec(spec, {result.call_id: result})
    assert not outcome.ok and outcome.reason == "call_not_found"


def test_rejects_fingerprint_mismatch() -> None:
    result = make_result()
    spec = make_spec(result)
    spec = spec.model_copy(
        update={"evidence": ChartEvidence(call_id=result.call_id,
                                          query_fingerprint="0" * 64,
                                          result_hash=result.result_hash)}
    )
    outcome = verify_chart_spec(spec, {result.call_id: result})
    assert not outcome.ok and outcome.reason == "fingerprint_mismatch"


def test_rejects_hash_mismatch() -> None:
    result = make_result()
    spec = make_spec(result)
    spec = spec.model_copy(
        update={"evidence": ChartEvidence(call_id=result.call_id,
                                          query_fingerprint=result.query_fingerprint,
                                          result_hash="f" * 64)}
    )
    outcome = verify_chart_spec(spec, {result.call_id: result})
    assert not outcome.ok and outcome.reason == "hash_mismatch"


def test_rejects_label_not_in_result() -> None:
    result = make_result()
    spec = make_spec(result, rows=[{"label": "华北", "value": 1.0}])
    outcome = verify_chart_spec(spec, {result.call_id: result})
    assert not outcome.ok and outcome.reason == "label_not_in_result"


def _bad_cases() -> list[Path]:
    return sorted(BAD_DIR.glob("*.json"))


def test_bad_cases_present() -> None:
    assert len(_bad_cases()) == 10


@pytest.mark.parametrize("path", _bad_cases(), ids=lambda p: p.stem)
def test_bad_cases(path: Path) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    result = make_result()
    spec = ChartSpec.model_validate(payload["spec"])
    outcome = verify_chart_spec(spec, {result.call_id: result})
    assert not outcome.ok, f"{path.name} 应被拒绝却通过了"
    assert outcome.reason == payload["expect_reason"], path.name
