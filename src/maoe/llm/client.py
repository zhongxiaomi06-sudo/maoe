"""Native Ollama client for explicitly selected, installed local models."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from maoe.llm.contracts import read_object


@dataclass
class LLMResponse:
    content: str
    model: str
    usage_input_tokens: int | None = None
    usage_output_tokens: int | None = None
    cost: float = 0.0
    finish_reason: str = ""


class LocalModelError(ValueError):
    """Local preflight failed before sending a prompt."""


class _Message(BaseModel):
    model_config = ConfigDict(strict=True)
    role: Literal["assistant"]
    content: str
    tool_calls: list = Field(default_factory=list, max_length=0)


class _Chat(BaseModel):
    model_config = ConfigDict(strict=True)
    model: str
    message: _Message
    done: bool
    done_reason: Literal["stop", "length"]
    prompt_eval_count: int | None = Field(None, ge=0)
    eval_count: int | None = Field(None, ge=0)


_MODEL = re.compile(r"(?:[A-Za-z0-9][\w.-]*/)?[A-Za-z0-9][\w.-]*(?::[A-Za-z0-9][\w.-]*)?", re.ASCII)


def _local_installation(tags: dict, model: str) -> bool:
    """A cloud alias can have a local name. Verify the backing model on every call."""
    entries = tags.get("models")
    if not isinstance(entries, list):
        return False
    names = {model.removesuffix(":latest"), model} if model.endswith(":latest") else {model}
    if ":" not in model:
        names.add(model + ":latest")
    matches = [
        entry
        for entry in entries
        if isinstance(entry, dict) and (entry.get("name") in names or entry.get("model") in names)
    ]
    if len(matches) != 1:
        return False
    entry = matches[0]
    details = entry.get("details")
    return (
        entry.get("name") in names
        and entry.get("model") in names
        and type(entry.get("size")) is int
        and entry["size"] > 0
        and isinstance(details, dict)
        and details.get("format") in ("gguf", "safetensors", "mlx")
        and not any(k in data for data in (entry, details) for k in ("remote_host", "remote_model"))
    )


class LLMClient:
    def __init__(self, port: int = 11434, *, transport: httpx.MockTransport | None = None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid_ollama_port")
        self._client = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            follow_redirects=False,
            timeout=120.0,
            transport=transport,
        )

    async def _check_local(self, model: str) -> None:
        if not _MODEL.fullmatch(model) or "cloud" in model.lower():
            raise LocalModelError("invalid_local_model_name")
        try:
            response = await self._client.get("/api/tags")
            response.raise_for_status()
            local = _local_installation(read_object(response.content), model)
        except (httpx.HTTPError, ValueError, TypeError):
            raise LocalModelError("ollama_inventory_unavailable") from None
        if not local:
            raise LocalModelError("local_model_not_verified")

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        limit = 1024 if max_tokens is None else max_tokens
        if type(limit) is not int or limit <= 0:
            raise LocalModelError("invalid_output_limit")
        await self._check_local(model)
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "truncate": False,
            "shift": False,
            "options": {"temperature": temperature, "num_predict": limit},
        }
        if response_format is not None:
            body["format"] = (
                "json" if response_format == {"type": "json_object"} else response_format
            )
        response = await self._client.post("/api/chat", json=body)
        response.raise_for_status()
        payload = read_object(response.content)
        try:
            result = _Chat.model_validate(payload)
        except ValueError:
            raise ValueError("invalid_ollama_response") from None
        if not result.done or result.model.removesuffix(":latest") != model.removesuffix(":latest"):
            raise ValueError("incomplete_or_mismatched_response")
        if "remote_host" in payload or "remote_model" in payload or "error" in payload:
            raise ValueError("unexpected_ollama_response")
        return LLMResponse(
            content=result.message.content,
            model=result.model,
            usage_input_tokens=result.prompt_eval_count,
            usage_output_tokens=result.eval_count,
            finish_reason=result.done_reason,
        )

    async def chat_json(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        return await self.chat(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format or {"type": "json_object"},
        )

    async def close(self) -> None:
        await self._client.aclose()
