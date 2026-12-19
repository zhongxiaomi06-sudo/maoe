from __future__ import annotations

import pytest

from maoe.llm.client import LLMResponse
from maoe.orchestrator.agent_orchestrator import EngineResult, MAOEEngine


def test_engine_result_model() -> None:
    r = EngineResult(
        task_id="t1",
        description="test",
        subtask_count=2,
        completed_count=1,
        failed_count=1,
        total_cost=0.005,
        total_tokens=5000,
        status="completed",
        subtask_results=[
            {"id": "st-1", "status": "completed", "model": "gpt-4o-mini"},
            {"id": "st-2", "status": "failed", "model": "gpt-4o"},
        ],
    )
    assert r.completed_count == 1
    assert r.failed_count == 1
    assert len(r.subtask_results) == 2
    assert '"task_id":"t1"' in r.model_dump_json()


class _FakeLLMClient:
    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        prompt = messages[-1]["content"]
        if "Break the user request" in prompt:
            content = (
                '{"subtasks":[{"id":"st-1","description":"Build the MAOE core",'
                '"dependencies":[]}]}'
            )
            usage = (100, 50, 0.005)
        elif "Analyze the complexity" in prompt:
            content = (
                '{"level":3,"score":0.6,"reasoning":"moderate",'
                '"factors":{"scope":0.5,"difficulty":0.5,'
                '"dependencies":0.5,"domain_knowledge":0.5}}'
            )
            usage = (30, 12, 0.0012)
        elif "Execute the following sub-task" in prompt:
            content = "Implemented the MAOE core with bootstrap loading and cost tracking."
            usage = (200, 120, 0.008)
        elif "Evaluate whether the sub-task output meets requirements" in prompt:
            content = '{"pass":true,"score":0.95,"reasoning":"meets requirements","issues":[]}'
            usage = (20, 10, 0.0008)
        else:
            content = "{}"
            usage = (10, 5, 0.0001)

        return LLMResponse(
            content=content,
            model=model,
            usage_input_tokens=usage[0],
            usage_output_tokens=usage[1],
            cost=usage[2],
            finish_reason="stop",
        )

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_engine_tracks_usage_and_serializes() -> None:
    engine = MAOEEngine(client=_FakeLLMClient())
    try:
        result = await engine.run("Build the MAOE core")
    finally:
        await engine.close()

    assert result.status == "completed"
    assert result.completed_count == 1
    assert result.failed_count == 0
    assert result.total_tokens == 542
    assert result.total_cost == pytest.approx(0.015, rel=1e-6)
    assert result.output.startswith("Implemented the MAOE core")
    assert result.subtask_results[0].quality_score == 0.95
    assert result.calls == 4
