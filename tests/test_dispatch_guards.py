"""Observe actual calls, independently of the engine's attempt counters."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from maoe.config import RunConfig
from maoe.llm import LLMResponse
from maoe.orchestrator import MAOEEngine

MARKER = "sk-" + "synthetic" * 2


class Recorder:
    def __init__(self, *descriptions: str) -> None:
        nodes = [
            {"id": f"n{i}", "description": text, "dependencies": []}
            for i, text in enumerate(descriptions or ("draft",))
        ]
        self.replies = {
            "Break": json.dumps({"subtasks": nodes}),
            "Analyze": '{"level":2,"score":0.4}',
            "Execute": "draft result",
            "Evaluate": '{"pass":true,"score":0.9}',
        }
        self.calls: list[str] = []
        self.advance_after = ""
        self.elapsed = 0
        self.active = self.peak = 0

    async def chat(self, model: str, messages: list[dict], **kwargs) -> LLMResponse:
        stage = messages[-1]["content"].split()[0]
        self.calls.append(stage)
        if stage == self.advance_after:
            # Cross the deadline without yielding to asyncio's timeout callback.
            self.elapsed += 10
        self.active += 1
        self.peak = max(self.peak, self.active)
        if stage == "Execute" and not self.advance_after:
            await asyncio.sleep(0)
        self.active -= 1
        return LLMResponse(self.replies[stage], model, 1, 1)

    async def close(self) -> None:
        pass


async def run(client: Recorder, runs_dir: Path | None = None, **settings):
    engine = MAOEEngine(config=RunConfig(**settings), client=client, runs_dir=runs_dir)
    try:
        return await engine.run("draft a short report")
    finally:
        await engine.close()


@pytest.mark.parametrize("limit,attempts", [(2, 0), (4, 1)])
async def test_refused_dispatch_does_not_charge_attempt_or_escalation(limit, attempts) -> None:
    client = Recorder()
    client.replies["Evaluate"] = '{"pass":false,"score":0.1}'
    result = await run(client, call_budget=limit)
    assert result.status == "failed" and result.error == "call_budget_exhausted"
    assert result.calls == len(client.calls) == limit
    node = result.subtask_results[0]
    assert node.attempts == client.calls.count("Execute") == attempts
    assert node.escalation_count == 0
    executed = [
        e for e in result.events if e["type"] == "call_finished" and e["stage"] == "execute"
    ]
    assert len(executed) == attempts
    if executed:
        assert node.model == executed[-1]["model"]


@pytest.mark.parametrize("in_plan", [True, False])
async def test_sensitive_text_stops_before_next_call_or_storage(tmp_path, in_plan) -> None:
    client = Recorder(MARKER if in_plan else "draft")
    if not in_plan:
        client.replies["Execute"] = MARKER
    result = await run(client, runs_dir=tmp_path)
    assert result.status == "failed"
    assert client.calls == (["Break"] if in_plan else ["Break", "Analyze", "Execute"])
    assert MARKER not in result.model_dump_json()
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert MARKER.encode() not in path.read_bytes()


@pytest.mark.parametrize("stage", ["Analyze", "Execute"])
async def test_deadline_blocks_next_call_even_without_a_yield(monkeypatch, stage) -> None:
    client = Recorder()
    client.advance_after = stage
    start = time.monotonic()
    with monkeypatch.context() as patch:
        patch.setattr(time, "monotonic", lambda: start + client.elapsed)
        result = await run(client, deadline_seconds=5)
    assert result.status == "failed" and result.error == "deadline_exceeded"
    assert client.calls[-1] == stage
    assert result.total_tokens == 2 * len(client.calls)


@pytest.mark.parametrize("budget,peak", [(2048, 1), (32_000, 2)])
async def test_concurrent_workers_wait_for_unused_reservation(budget, peak) -> None:
    client = Recorder("left", "right")
    # At 2048 only one reservation fits. With spare capacity the same workers overlap.
    async with asyncio.timeout(5):
        result = await run(client, max_concurrent=2, token_budget=budget, max_output_tokens=1024)
    assert result.status == "completed" and result.completed_count == 2
    assert client.peak == peak
    assert len(client.calls) == result.calls == 7
    assert result.total_tokens == 14
