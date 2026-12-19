"""Dispatch guard shared by planner, classifiers, workers, retries and reviewers."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable
from typing import Any

from maoe.llm import LLMResponse, LocalModelError
from maoe.runtime.journal import Execution


class RunError(Exception):
    """A safe, public failure code."""


class CallBudget:
    def __init__(self, state: Execution, client: Any, record: Callable, check_time: Callable):
        self.state = state
        self.client = client
        self.record = record
        self.check_time = check_time
        self.changed = asyncio.Condition()

    def bind(
        self, stage: str, node_id: str | None = None, *, on_dispatch: Callable | None = None
    ) -> BoundCalls:
        return BoundCalls(self, stage, node_id, on_dispatch)

    async def reserve(self, amount: int, meta: dict) -> int:
        s = self.state
        async with self.changed:
            while True:
                self.check_time()
                if s.overrun:
                    raise RunError("reservation_exceeded")
                if not s.usage_known:
                    raise RunError("usage_unknown")
                if s.calls >= s.config.call_budget:
                    raise RunError("call_budget_exhausted")
                if s.tokens + amount > s.config.token_budget:
                    raise RunError("token_budget_exhausted")
                if s.tokens + s.reserved + amount <= s.config.token_budget:
                    break
                # Another call could return unused tokens. Wait for settlement.
                await self.changed.wait()
            s.reserved += amount
            s.calls += 1
            self.record("call_reserved", **meta, call_id=s.calls, reserved=amount)
            return s.calls

    async def settle(
        self, amount: int, meta: dict, response: LLMResponse | None, rejected: bool
    ) -> None:
        s = self.state
        async with self.changed:
            s.reserved -= amount
            try:
                if response is None:
                    # A transport failure can conceal a completed inference. Injected
                    # test doubles have no external side effects or provider invoice.
                    if not rejected and s.backend != "injected":
                        s.usage_known = False
                    self.record("call_failed", **meta, usage_known=s.usage_known)
                    return
                inp, out = response.usage_input_tokens, response.usage_output_tokens
                cost = response.cost
                if (
                    type(inp) is not int
                    or inp < 0
                    or type(out) is not int
                    or out < 0
                    or type(cost) not in (int, float)
                    or not math.isfinite(cost)
                    or cost < 0
                ):
                    s.usage_known = False
                    self.record("usage_unknown", **meta)
                    raise RunError("usage_unknown")
                s.tokens += inp + out
                s.cost += cost
                exceeded = inp + out > amount or out > meta["max_tokens"]
                if exceeded:
                    # Preserve the measured overrun and stop dispatching.
                    s.overrun = True
                self.record(
                    "call_finished",
                    **meta,
                    input_tokens=inp,
                    output_tokens=out,
                    cost=cost,
                    overrun=exceeded,
                )
                if exceeded:
                    raise RunError("reservation_exceeded")
            finally:
                self.changed.notify_all()


class BoundCalls:
    def __init__(
        self, budget: CallBudget, stage: str, node_id: str | None, on_dispatch: Callable | None
    ):
        self.budget = budget
        self.stage = stage
        self.on_dispatch = on_dispatch
        self.node_id = node_id

    async def chat_json(self, **kwargs) -> LLMResponse:
        kwargs.setdefault("response_format", {"type": "json_object"})
        return await self.chat(**kwargs)

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0,
        max_tokens: int | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        b = self.budget
        config = b.state.config
        size = sum(len(m["content"].encode()) for m in messages)
        if size > config.context_bytes:
            raise RunError("context_too_large")
        cap = min(max_tokens or config.max_output_tokens, config.max_output_tokens)
        # Conservative UTF-8 byte proxy plus template allowance. Actual token
        # counts come from the response; a custom model template can exceed this.
        amount = size + 128 + cap
        meta = dict(stage=self.stage, node_id=self.node_id, model=model, max_tokens=cap)
        meta["call_id"] = await b.reserve(amount, meta)
        response = None
        rejected = True
        try:
            b.check_time()
            if self.on_dispatch:
                self.on_dispatch(model)
            rejected = False
            async with asyncio.timeout(config.timeout_seconds):
                response = await b.client.chat(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=cap,
                    response_format=response_format,
                )
        except LocalModelError as exc:
            rejected = True
            raise RunError("local_model_unavailable") from exc
        except TimeoutError as exc:
            raise RunError("request_timeout") from exc
        finally:
            await b.settle(amount, meta, response, rejected)
        b.check_time()
        if response.finish_reason not in ("", "stop"):
            raise RunError("incomplete_response")
        if len(response.content.encode()) > config.context_bytes:
            raise RunError("output_too_large")
        return response
