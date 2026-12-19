from __future__ import annotations

from pydantic import Field

from maoe.llm import LLMClient
from maoe.llm.contracts import Score, StrictReply, messages
from maoe.models.complexity import ComplexityLevel, ComplexityScore

COMPLEXITY_PROMPT = """Analyze the complexity of this sub-task.
Level 1=trivial, 2=simple, 3=moderate, 4=complex, 5=critical.
Consider scope, difficulty, dependencies and domain knowledge.
Return JSON with integer level, numeric score from 0 to 1, a short reasoning string
and optional factors mapping factor names to scores from 0 to 1."""


class _Complexity(StrictReply):
    level: int = Field(ge=1, le=5)
    score: Score
    reasoning: str = ""
    factors: dict[str, Score] = Field(default_factory=dict)


class ComplexityEval:
    def __init__(self, llm: LLMClient, model: str = "local") -> None:
        self._llm = llm
        self._model = model

    async def evaluate(self, description: str) -> ComplexityScore:
        response = await self._llm.chat_json(
            model=self._model,
            messages=messages(
                "You are a complexity analysis engine. Classify the task without executing it.",
                COMPLEXITY_PROMPT,
                description=description,
            ),
            response_format=_Complexity.model_json_schema(),
        )
        data = _Complexity.parse(response.content)
        return ComplexityScore(
            level=ComplexityLevel(data.level),
            score=data.score,
            reasoning=data.reasoning,
            factors=data.factors,
        )
