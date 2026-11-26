from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "eval" / "cases"
BAD = CASES / "bad"
TOOLS = {"resolve_entity", "query_current_price", "query_orders", "analyze_current_data"}
CHECK_TYPES = {"row_count", "sum_value", "min_rows", "error_code", "none"}


def _load(directory: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))]


def test_case_count() -> None:
    assert len(_load(CASES)) == 30
    assert len(_load(BAD)) == 10


def test_turn_distribution() -> None:
    cases = _load(CASES)
    single = [c for c in cases if len(c["messages"]) == 1]
    double = [c for c in cases if len(c["messages"]) == 2]
    assert len(single) == 20
    assert len(double) == 10


def test_ids_unique() -> None:
    cases = _load(CASES)
    assert len({c["id"] for c in cases}) == len(cases)


def test_all_cases_valid() -> None:
    for case in _load(CASES):
        assert case["tenant_id"].startswith("t_")
        assert 1 <= len(case["messages"]) <= 2
        expect = case["expect"]
        assert set(expect["tools_must"]) <= TOOLS
        assert set(expect["tools_forbid"]) <= TOOLS
        for call in expect["calls"]:
            assert call["tool"] in TOOLS
            assert isinstance(call["args"], dict)
        check = expect["check"]
        assert check["type"] in CHECK_TYPES
        if check["type"] in {"row_count", "sum_value"}:
            assert check["oracle_sql"].strip().lower().startswith("select")


def test_aggregate_cases_forbid_detail_tools() -> None:
    for case in _load(CASES):
        if "analyze_current_data" in case["expect"]["tools_must"]:
            assert set(case["expect"]["tools_forbid"]) <= {"query_orders", "query_current_price"}


def test_bad_cases_valid() -> None:
    reasons = set()
    for payload in _load(BAD):
        assert payload["kind"]
        assert "spec" in payload
        reasons.add(payload["expect_reason"])
    assert reasons == {
        "hash_mismatch", "call_not_found", "fingerprint_mismatch",
        "missing_evidence", "label_not_in_result",
    }


@pytest.mark.parametrize("name", ["c01", "c11", "c25", "c30"])
def test_spot_check(name: str) -> None:
    case = json.loads((CASES / f"{name}.json").read_text(encoding="utf-8"))
    assert case["id"] == name
