from __future__ import annotations

import json

import pytest

from maoe.llm import LLMResponse
from maoe.quality import QualityGate


class Reviewer:
    def __init__(self, content: str):
        self.content = content
        self.calls = []

    async def chat_json(self, **kwargs) -> LLMResponse:
        self.calls.append(kwargs)
        return LLMResponse(self.content, kwargs["model"])


@pytest.mark.parametrize(
    "content",
    [
        "not-json",
        "null",
        '{"pass":"false","score":1}',
        '{"pass":1,"score":1}',
        '{"pass":true,"score":false}',
        '{"pass":true,"score":"0.8"}',
        '{"pass":true,"score":1.1}',
        '{"pass":true,"score":-0.1}',
        '{"pass":true,"score":NaN}',
        '{"pass":true}',
        '{"pass":false,"pass":true,"score":0.9}',
        '{"pass":true,"score":1,"issues":"ok"}',
        '{"pass":true,"score":1,"extra":false}',
    ],
)
async def test_invalid_quality_json_does_not_pass(content) -> None:
    verdict = await QualityGate(Reviewer(content)).check("request", "a substantial output")
    assert not verdict.passed
    assert verdict.score == 0.0
    assert "Warning" in verdict.reasoning


async def test_empty_output_fails_before_review() -> None:
    reviewer = Reviewer('{"pass":true,"score":1}')
    assert not (await QualityGate(reviewer).check("request", " \n ")).passed
    assert not reviewer.calls


@pytest.mark.parametrize("passed", [True, False])
async def test_full_review_preserves_score_and_verdict(passed: bool) -> None:
    reviewer = Reviewer(json.dumps({"pass": passed, "score": 0.7}))
    output = "x" * 5000 + "\ncrucial evidence"
    verdict = await QualityGate(reviewer, "reviewer").check("request", output)
    assert verdict.passed is passed
    assert verdict.score == 0.7
    call = reviewer.calls[0]
    assert call["model"] == "reviewer"
    assert "pass" in call["response_format"]["properties"]
    raw = call["messages"][-1]["content"].split("\nInput JSON:\n", 1)[1]
    assert json.loads(raw)["output"] == output
