from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from tools.spec_lint import (
    check_cards,
    check_contracts,
    check_paths_in_tree,
    check_placeholders,
    parse_tree,
    split_sections,
)

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "DEV_SPEC.md"
GENERATED = ("data/", "web/node_modules/", "web/dist/", ".pytest_cache/")


def _spec_text() -> str:
    return SPEC.read_text(encoding="utf-8")


def test_spec_declared_files_exist() -> None:
    """规格目录结构里声明的文件必须都存在。"""
    sections = split_sections(_spec_text())
    declared = parse_tree(sections[7][1])
    assert declared, "目录树解析为空"
    missing: list[str] = []
    for path in sorted(declared):
        if path.startswith(GENERATED) or "*" in path:
            continue
        if not (ROOT / path).exists():
            missing.append(path)
    assert not missing, f"规格声明但不存在: {missing}"


def test_task_cards_complete() -> None:
    assert check_cards(_spec_text()) == []


def test_contracts_complete() -> None:
    assert check_contracts(_spec_text()) == []


def test_no_placeholders() -> None:
    assert check_placeholders(_spec_text()) == []


def test_tree_paths_consistent() -> None:
    text = _spec_text()
    assert check_paths_in_tree(text, split_sections(text)) == []


def test_env_example_matches_settings() -> None:
    from app.config import _ENV_MAP, Settings

    keys = set()
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        keys.add(line.split("=", 1)[0])
    assert keys == set(_ENV_MAP.values()), "`.env.example` 与 Settings 不一致"
    assert set(_ENV_MAP) == set(Settings.model_fields)


def test_entrypoints_are_real() -> None:
    """启动入口必须真的能起来并响应 /health，而不是空壳。"""
    port = 8123
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.time() + 20
        last_error: Exception | None = None
        while time.time() < deadline:
            if process.poll() is not None:
                stderr = process.stderr.read().decode("utf-8", "replace") if process.stderr else ""
                raise AssertionError(f"uvicorn 提前退出: {stderr[-800:]}")
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/health", timeout=1.0)
                if response.status_code == 200:
                    assert response.json()["status"] == "ok"
                    return
            except httpx.HTTPError as exc:
                last_error = exc
            time.sleep(0.3)
        raise AssertionError(f"启动超时: {last_error}")
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_readme_commands_are_runnable() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```bash\n(.*?)```", text, re.DOTALL)
    assert blocks, "README 缺少 bash 命令块"
    allowed = ("python", "cd ", "npm ", "curl ", "sqlite3 ")
    for block in blocks:
        for line in block.splitlines():
            command = line.strip()
            if not command or command.startswith("#"):
                continue
            assert command.startswith(allowed), f"README 命令无法识别: {command}"
