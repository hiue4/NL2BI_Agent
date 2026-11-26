"""FastAPI 入口：鉴权 → 策略 → Tool Loop → SSE（T16）。"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import __version__
from app.config import Settings, get_settings
from app.errors import AppError, ErrorCode, to_http_error
from app.llm.base import ChatModel
from app.llm.openai_compat import OpenAICompatModel
from app.policy import decide
from app.prompts import SYSTEM_PROMPT
from app.runtime.context import build_context
from app.runtime.events import DONE, ERROR, META, SSEEvent, to_sse
from app.runtime.loop import run_turn
from app.tools.impl import ToolContext

logger = logging.getLogger("nl2bi")


class ChatRequest(BaseModel):
    session_id: str = Field(default="s_1", max_length=64)
    message: str = Field(min_length=1, max_length=500)
    history: list[dict[str, Any]] = Field(default_factory=list)


def _require_tenant(request: Request) -> str:
    tenant_id = (request.headers.get("x-tenant-id") or "").strip()
    if not tenant_id:
        raise AppError(ErrorCode.E_UNAUTHENTICATED, "missing X-Tenant-Id")
    if not tenant_id.startswith("t_"):
        raise AppError(ErrorCode.E_TENANT_FORBIDDEN, f"tenant={tenant_id}")
    return tenant_id


def create_app(model: ChatModel | None = None, settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="NL2BI Agent", version=__version__)
    app.state.settings = settings or get_settings()
    app.state.model = model

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.post("/api/chat")
    def chat(req: ChatRequest, request: Request) -> StreamingResponse:
        try:
            tenant_id = _require_tenant(request)
        except AppError as exc:
            return to_http_error(exc)

        cfg: Settings = request.app.state.settings
        chat_model = request.app.state.model or OpenAICompatModel(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model=cfg.llm_model,
        )
        turn_id = f"t_{uuid.uuid4().hex[:8]}"

        def stream() -> Iterator[str]:
            events: list[SSEEvent] = []
            yield to_sse(SSEEvent(META, {"session_id": req.session_id, "turn_id": turn_id}))

            messages = build_context(
                history=[*req.history, {"role": "user", "content": req.message}],
                window_turns=cfg.history_window_turns,
                max_chars=cfg.tool_result_max_chars,
                system_prompt=SYSTEM_PROMPT,
            )
            ctx = ToolContext(
                db_path=cfg.db_path,
                tenant_id=tenant_id,
                max_age_hours=cfg.snapshot_max_age_hours,
            )
            failed = False
            try:
                run_turn(
                    model=chat_model,
                    ctx=ctx,
                    decision=decide(req.message),
                    messages=messages,
                    emit=events.append,
                    max_llm_steps=cfg.max_llm_steps,
                )
            except AppError as exc:
                failed = True
                logger.warning("turn failed: %s detail=%s", exc.code.value, exc.detail)
                yield from (to_sse(event) for event in events)
                yield to_sse(
                    SSEEvent(ERROR, {"code": exc.code.value, "message": exc.user_message})
                )

            if not failed:
                yield from (to_sse(event) for event in events)
                yield to_sse(SSEEvent(DONE, {"turn_id": turn_id}))

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # 有构建产物时顺带托管前端，`python -m uvicorn app.main:app` 就能直接打开页面
    dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")

    return app


app = create_app()
