"""A closed, deterministic model double. Every join reads its direct parent outputs."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass

from maoe.llm import LLMResponse
from maoe.llm.contracts import read_object
from maoe.models.routing import DEFAULT_MODELS


@dataclass(frozen=True)
class Case:
    entries: dict[str, list[int]]
    faulty_attempts: int
    expected: dict[str, int]

    @property
    def goal(self) -> str:
        return "Reconcile ledger in cents.\n" + json.dumps(self.entries, sort_keys=True)

    def matches(self, output: str) -> bool:
        # Require exactly one JSON object. Reject duplicate keys, booleans and floats.
        try:
            answer = read_object(output)
        except (ValueError, TypeError):
            return False
        return answer == self.expected and all(type(n) is int for n in answer.values())


# Hand-calculated oracles stay outside the client's inputs and the quality gate.
CASES = {
    "ledger": Case(
        {"sales": [1200, 3200, 1599], "refunds": [100, 299], "collections": [2500, 3000]},
        0,
        {"net": 5600, "collections": 5500, "balance": 100},
    ),
    "ledger-retry": Case(
        {"sales": [899, 4500, 999, 99], "refunds": [497], "collections": [2050, 4000]},
        2,
        {"net": 6000, "collections": 6050, "balance": -50},
    ),
}
# The short, independent collections branch is listed before the longer net path.
PARENTS = {
    "collections": [],
    "sales": [],
    "refunds": [],
    "net": ["sales", "refunds"],
    "balance": ["net", "collections"],
}
DELAY_MS = {"collections": 4, "sales": 6, "refunds": 6, "net": 5, "balance": 4}
MICROCREDITS = {model.name: 2**i for i, model in enumerate(DEFAULT_MODELS)}


def _units(text: str) -> int:
    return (len(text.encode()) + 3) // 4


class LedgerClient:
    """Implements chat only, without a transport or provider credentials."""

    def __init__(self, faulty_attempts: int) -> None:
        self.faults_left = faulty_attempts

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0,
        max_tokens: int | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        header, raw = messages[-1]["content"].split("\nInput JSON:\n", 1)
        data = json.loads(raw)
        node, _, args = data["description"].partition(" ")
        if header.startswith("Break the user request"):
            source = json.loads(data["description"].split("\n", 1)[1])
            reply = {
                "subtasks": [
                    {
                        "id": key,
                        "description": key if parents else f"{key} {json.dumps(source[key])}",
                        "role": "analyst" if parents else "collector",
                        "dependencies": parents,
                    }
                    for key, parents in PARENTS.items()
                ]
            }
        elif header.startswith("Analyze the complexity"):
            level = {"net": 3, "balance": 4}.get(node, 2)
            reply = {"level": level, "score": level / 5, "reasoning": "fixture", "factors": {}}
        elif header.startswith("Execute the following sub-task"):
            await asyncio.sleep(DELAY_MS[node] / 1000)
            reply = self._execute(node, args, data["dep_context"])
        elif header.startswith("Evaluate whether"):
            # This gate checks completeness only. It never sees the answer key.
            passed = json.loads(data["output"]).get("complete", True)
            reply = {
                "pass": passed,
                "score": 0.7 if passed else 0.2,
                "reasoning": "complete" if passed else "incomplete batch",
                "issues": [],
            }
        else:
            raise ValueError("Unsupported benchmark prompt")

        content = json.dumps(reply, sort_keys=True)
        inp = _units(json.dumps([messages, response_format], ensure_ascii=False, sort_keys=True))
        out = _units(content)
        if max_tokens is not None and out > max_tokens:
            raise ValueError("Fixture reply exceeds output limit")
        return LLMResponse(
            content=content,
            model=model,
            usage_input_tokens=inp,
            usage_output_tokens=out,
            cost=MICROCREDITS[model] * (inp + 2 * out) / 1_000_000,
            finish_reason="stop",
        )

    def _execute(self, node: str, args: str, context: str) -> dict:
        if not PARENTS[node]:
            value = sum(json.loads(args))
            if node == "sales" and self.faults_left:
                self.faults_left -= 1
                return {node: value - 1, "complete": False}
            return {node: value}

        parents = json.loads(context)
        if set(parents) != set(PARENTS[node]):
            raise ValueError("Missing or extraneous dependency")
        values = {key: json.loads(body)[key] for key, body in parents.items()}
        if node == "net":
            return {"net": values["sales"] - values["refunds"]}
        return {**values, "balance": values["net"] - values["collections"]}

    async def close(self) -> None:
        pass
