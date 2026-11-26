from __future__ import annotations

from app.errors import ERROR_SPECS, TOOL_LEVEL_CODES, AppError, ErrorCode
from app.tools.names import TOOL_DISPLAY
from app.tools.registry import TOOLS, registry_version


def test_error_codes_unique_and_mapped() -> None:
    codes = list(ErrorCode)
    assert len(codes) == len(set(codes)) == 8
    assert set(ERROR_SPECS) == set(codes)
    messages = [spec.user_message for spec in ERROR_SPECS.values()]
    assert len(messages) == len(set(messages)), "每个错误码必须有独立文案"


def test_tool_level_codes_are_200() -> None:
    assert TOOL_LEVEL_CODES == {
        ErrorCode.E_ARG_INVALID,
        ErrorCode.E_ENTITY_AMBIGUOUS,
        ErrorCode.E_ENTITY_NOT_FOUND,
        ErrorCode.E_RANGE_UNSUPPORTED,
    }
    for code in TOOL_LEVEL_CODES - {ErrorCode.E_ARG_INVALID}:
        assert ERROR_SPECS[code].http_status == 200


def test_errors_are_distinguishable() -> None:
    stale = AppError(ErrorCode.E_SNAPSHOT_STALE)
    missing = AppError(ErrorCode.E_ENTITY_NOT_FOUND)
    assert stale.code is not missing.code
    assert stale.user_message != missing.user_message
    assert stale.http_status != missing.http_status


def test_tool_name_display_mapping_complete() -> None:
    assert set(TOOL_DISPLAY) == {spec.name for spec in TOOLS}
    assert len(TOOLS) == 4


def test_registry_version_stable() -> None:
    assert registry_version() == registry_version()
    assert len(registry_version()) == 16
