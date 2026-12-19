from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, StringConstraints, field_validator

from maoe.llm import LLMClient
from maoe.llm.contracts import StrictReply, messages
from maoe.models.task import SubTask, Task

DECOMPOSE_PROMPT = """Break the user request into concrete, actionable sub-tasks.
Use one node for a simple answer. For complex goals, split independent work and add a
final synthesis node that depends on the supporting outputs. Preserve the requested
language and constraints in self-contained descriptions. Specify only text deliverables.
Use 1 to {max_subtasks} nodes. IDs must be unique. List direct dependencies by exact ID.
Return JSON like {{"subtasks":[{{"id":"a","description":"...","role":"writer",
"dependencies":[]}}]}}."""

_NodeID = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


class _Node(StrictReply):
    id: _NodeID
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    role: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = (
        "worker"
    )
    dependencies: list[_NodeID]

    @field_validator("dependencies")
    @classmethod
    def unique_dependencies(cls, ids: list[str]) -> list[str]:
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate_dependency")
        return ids


class _Plan(StrictReply):
    subtasks: list[_Node] = Field(min_length=1)


@dataclass
class ParseResult:
    task: Task
    subtask_count: int
    dependency_count: int


class TaskParser:
    def __init__(self, llm: LLMClient, model: str = "local") -> None:
        self._llm = llm
        self._model = model

    async def parse(self, description: str, max_subtasks: int = 8) -> ParseResult:
        if not description.strip() or not 1 <= max_subtasks <= 64:
            raise ValueError("invalid_planning_request")
        schema = _Plan.model_json_schema()
        schema["properties"]["subtasks"]["maxItems"] = max_subtasks
        response = await self._llm.chat_json(
            model=self._model,
            messages=messages(
                "You are a precise task decomposition engine. Return only the plan.",
                DECOMPOSE_PROMPT.format(max_subtasks=max_subtasks),
                description=description,
            ),
            response_format=schema,
        )
        plan = _Plan.parse(response.content)
        if len(plan.subtasks) > max_subtasks:
            raise ValueError("too_many_subtasks")
        nodes = [SubTask(**node.model_dump()) for node in plan.subtasks]
        task = Task(id=f"task-{uuid.uuid4().hex[:8]}", description=description, subtasks=nodes)
        return ParseResult(task, len(nodes), sum(len(node.dependencies) for node in nodes))
