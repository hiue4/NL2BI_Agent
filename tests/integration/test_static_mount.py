from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


@pytest.mark.skipif(not (DIST / "index.html").exists(), reason="前端未构建")
def test_root_serves_spa(db_path: str) -> None:
    client = TestClient(create_app(settings=Settings(db_path=db_path)))
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "<div id=\"root\"" in response.text


def test_api_still_works_after_mount(db_path: str) -> None:
    client = TestClient(create_app(settings=Settings(db_path=db_path)))
    assert client.get("/health").json()["status"] == "ok"
    response = client.post("/api/chat", json={"session_id": "s1", "message": "耳机多少钱"})
    assert response.status_code == 401
