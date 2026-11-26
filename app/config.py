"""统一配置入口。

环境变量与 :class:`Settings` 字段的对应关系由 :func:`get_settings` 显式维护，
W03 的守护测试会校验 `.env.example` 与这里保持一致。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel


class Settings(BaseModel):
    db_path: str = "data/nl2bi.db"
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    max_llm_steps: int = 6
    snapshot_max_age_hours: int = 24
    history_window_turns: int = 8
    tool_result_max_chars: int = 4000


_ENV_MAP: dict[str, str] = {
    "db_path": "DB_PATH",
    "llm_base_url": "LLM_BASE_URL",
    "llm_api_key": "LLM_API_KEY",
    "llm_model": "LLM_MODEL",
    "max_llm_steps": "MAX_LLM_STEPS",
    "snapshot_max_age_hours": "SNAPSHOT_MAX_AGE_HOURS",
    "history_window_turns": "HISTORY_WINDOW_TURNS",
    "tool_result_max_chars": "TOOL_RESULT_MAX_CHARS",
}


_INT_FIELDS = frozenset(
    {"max_llm_steps", "snapshot_max_age_hours", "history_window_turns", "tool_result_max_chars"}
)


def load_dotenv(path: Path | None = None) -> None:
    """把仓库根目录的 `.env` 读进环境变量（已存在的环境变量优先）。

    不引入 python-dotenv：格式就是 KEY=VALUE，够用且少一个依赖。
    """
    env_file = path or Path(__file__).resolve().parents[1] / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_settings() -> Settings:
    """从环境变量读配置（先加载 `.env`）；未设置的项使用默认值。"""
    load_dotenv()
    values: dict[str, object] = {}
    for field, env_name in _ENV_MAP.items():
        raw = os.environ.get(env_name)
        if raw is None or raw == "":
            continue
        values[field] = int(raw) if field in _INT_FIELDS else raw
    return Settings(**values)


@lru_cache(maxsize=1)
def get_cached_settings() -> Settings:
    return get_settings()
