from __future__ import annotations

import os

from app.config import get_settings, load_dotenv


def test_dotenv_is_loaded(tmp_path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# 注释行\nLLM_API_KEY=sk-test-123\nMAX_LLM_STEPS=3\n", encoding="utf-8"
    )
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("MAX_LLM_STEPS", raising=False)

    load_dotenv(env_file)
    assert os.environ["LLM_API_KEY"] == "sk-test-123"
    settings = get_settings()
    assert settings.llm_api_key == "sk-test-123"
    assert settings.max_llm_steps == 3


def test_existing_env_wins(tmp_path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=from-file\n", encoding="utf-8")
    monkeypatch.setenv("LLM_MODEL", "from-env")

    load_dotenv(env_file)
    assert os.environ["LLM_MODEL"] == "from-env"


def test_without_dotenv_still_defaults(tmp_path) -> None:
    load_dotenv(tmp_path / "missing.env")
    assert get_settings().db_path == "data/nl2bi.db"
