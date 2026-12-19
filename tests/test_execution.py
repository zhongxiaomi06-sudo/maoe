from __future__ import annotations

import asyncio
import json
from collections import Counter

import pytest

from maoe.config import RunConfig
from maoe.llm import LLMResponse
from maoe.orchestrator import MAOEEngine


class BranchClient:
    def __init__(self, edges=None, fault=None):
        self.edges = edges or [("a", []), ("b", ["a"]), ("c", ["b"]), ("d", [])]
        self.fault = fault
        self.calls = Counter()
        self.started = asyncio.Event()
        self.released = asyncio.Event()
        self.cancelled = []

    async def chat(self, model, messages, **kw):
        prompt, raw = messages[-1]["content"].split("\nInput JSON:\n")
        data = json.loads(raw)
        key = data["description"]
        stage = prompt.split()[0]
        self.calls[stage, key] += 1
        if stage == "Break":
            reply = json.dumps(
                {
                    "subtasks": [
                        {"id": n, "description": n, "dependencies": deps} for n, deps in self.edges
                    ]
                }
            )
        elif stage == "Analyze":
            reply = '{"level":2,"score":0.5}'
        elif stage == "Evaluate":
            reply = '{"pass":true,"score":0.75}'
        else:
            if self.fault == "slow":
                self.started.set()
                try:
                    await self.released.wait()
                except asyncio.CancelledError:
                    self.cancelled.append(key)
                    raise
            if key == "a":
                if self.fault == "fail":
                    raise RuntimeError("private payload")
                if self.fault == "unknown":
                    return LLMResponse("answer", model)
                if self.fault == "overrun":
                    return LLMResponse("answer", model, 40000, 5)
                if self.fault == "transient" and self.calls["Execute", "a"] == 1:
                    raise ConnectionError("do not leak this")
                if self.fault == "truncated":
                    return LLMResponse("truncated", model, 10, 2, finish_reason="length")
            if self.fault == "join":
                if key == "d":
                    await self.released.wait()
                if key == "b":
                    self.released.set()
            deps = json.loads(data["dep_context"])
            parents = dict(self.edges)[key]
            assert deps == {p: "done-" + p for p in parents}
            reply = "done-" + key
        return LLMResponse(reply, model, 10, 2, 0.00002, "stop")

    async def close(self):
        pass


@pytest.mark.parametrize(
    "edges,code",
    [
        ([("x", []), ("x", [])], "duplicate_id"),
        ([("x", ["z"])], "unknown_dependency"),
        ([("x", ["y"]), ("y", ["x"])], "dependency_cycle"),
    ],
)
async def test_plan_failure_has_no_fake_nodes_and_preserves_usage(edges, code):
    client = BranchClient(edges=edges)
    result = await MAOEEngine(client=client).run("input")
    assert result.error == code and result.status == "failed"
    assert not result.output and not result.subtask_results
    assert result.total_tokens == 12 and result.total_cost == 0.00002
    assert client.calls == {("Break", "input"): 1}


async def test_branch_failure_preserves_independent_output():
    client = BranchClient(fault="fail")
    result = await MAOEEngine(client=client).run("input")
    nodes = result.subtask_results
    assert result.status == "failed" and not result.output
    assert [n.status for n in nodes] == ["failed", "blocked", "blocked", "completed"]
    assert nodes[-1].output == "done-d" and nodes[2].blocked_by == ["a"]
    assert not any(k in ("b", "c") for _, k in client.calls)
    assert "private payload" not in result.model_dump_json()


async def test_ready_does_not_wait_for_unrelated_root_or_pass_transitive_context():
    client = BranchClient(fault="join")
    result = await MAOEEngine(RunConfig(deadline_seconds=2, max_concurrent=2), client=client).run(
        "input"
    )
    assert result.status == "completed", result.error
    assert result.output == "done-c\n\ndone-d"
    assert client.released.is_set()


async def test_transient_retry_is_not_an_upgrade():
    client = BranchClient(fault="transient")
    result = await MAOEEngine(client=client).run("input")
    assert result.status == "completed"
    assert result.subtask_results[0].attempts == 2
    assert result.subtask_results[0].escalation_count == 0
    assert result.total_tokens == (result.calls - 1) * 12


@pytest.mark.parametrize(
    "fault,error",
    [
        ("unknown", "usage_unknown"),
        ("overrun", "reservation_exceeded"),
        ("truncated", "incomplete_response"),
    ],
)
async def test_invalid_metering_or_incomplete_content(fault, error):
    client = BranchClient(fault=fault)
    result = await MAOEEngine(RunConfig(strategy="serial"), client=client).run("input")
    assert result.status == "failed" and result.error == error
    assert result.usage_known == (fault != "unknown")
    assert not client.calls["Evaluate", "a"]
    if fault != "truncated":
        assert result.calls == 3
    if fault == "overrun":
        assert result.total_tokens == 40029


@pytest.mark.parametrize(
    "config,code",
    [
        (RunConfig(token_budget=10), "token_budget_exhausted"),
        (RunConfig(context_bytes=10), "context_too_large"),
        (RunConfig(call_budget=0), "call_budget_exhausted"),
    ],
)
async def test_guard_before_planning(config, code):
    client = BranchClient()
    result = await MAOEEngine(config, client=client).run("input")
    assert result.error == code and not client.calls and result.calls == 0


async def test_request_timeout_keeps_independent_accounting():
    client = BranchClient(fault="slow")
    result = await MAOEEngine(RunConfig(timeout_seconds=0.05), client=client).run("input")
    assert result.error == "request_timeout"
    assert result.failed_count == result.blocked_count == 2
    assert sorted(client.cancelled) == ["a", "d"]
    assert result.total_tokens == 36


async def test_cancellation_drains_workers_and_preserves_trace(tmp_path):
    client = BranchClient(fault="slow")
    engine = MAOEEngine(client=client, runs_dir=tmp_path)
    running = asyncio.create_task(engine.run("input"))
    async with asyncio.timeout(4):
        await client.started.wait()
        await asyncio.sleep(0)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
    assert sorted(client.cancelled) == ["a", "d"]
    f = next(tmp_path.glob("*/checkpoint.json"))
    state = json.loads(f.read_bytes())["payload"]
    assert state["events"][-1]["type"] == "cancelled"
    assert state["reserved"] == 0
    assert not list(tmp_path.glob("*/delivery.md"))
