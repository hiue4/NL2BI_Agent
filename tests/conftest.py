from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.seed import seed  # noqa: E402


@pytest.fixture()
def db_path(tmp_path: Path) -> str:
    path = tmp_path / "nl2bi.db"
    seed(str(path), reset=True)
    return str(path)


@pytest.fixture()
def tenant_id() -> str:
    return "t_acme"
