"""OpenAI 兼容适配器（DeepSeek 等）。"""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.errors import AppError, ErrorCode
from app.llm.base import ModelReply, ToolCallRequest


class OpenAICompatModel:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelReply:
        if not self.api_key:
            raise AppError(ErrorCode.E_UPSTREAM_FAILED, "llm_api_key 未配置")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
                timeout=self.timeout_s,
            )
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise AppError(
                ErrorCode.E_UPSTREAM_FAILED, f"llm http {exc.response.status_code}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise AppError(ErrorCode.E_UPSTREAM_FAILED, f"llm transport: {exc}") from exc

        return self._parse(body)

    @staticmethod
    def _parse(body: dict[str, Any]) -> ModelReply:
        try:
            choice = body["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AppError(ErrorCode.E_UPSTREAM_FAILED, "llm response shape invalid") from exc

        tool_calls: list[ToolCallRequest] = []
        for raw in message.get("tool_calls") or []:
            function = raw.get("function") or {}
            raw_args = function.get("arguments") or "{}"
            try:
                arguments = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError as exc:
                raise AppError(
                    ErrorCode.E_UPSTREAM_FAILED, "llm tool arguments not json"
                ) from exc
            tool_calls.append(
                ToolCallRequest(
                    call_id=str(raw.get("id") or f"call_{len(tool_calls)}"),
                    name=str(function.get("name", "")),
                    arguments=arguments,
                )
            )

        return ModelReply(
            content=message.get("content") or "",
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason", "stop"),
        )
