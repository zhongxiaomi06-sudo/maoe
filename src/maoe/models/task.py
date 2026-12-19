from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    ESCALATED = "escalated"


class SubTask(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    description: str = Field(min_length=1)
    role: str = Field(default="worker", min_length=1, max_length=80)
    dependencies: list[str] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.PENDING
    complexity_score: float | None = None
    complexity_level: str | None = None
    assigned_model: str | None = None
    assigned_tier: str | None = None
    token_budget: int | None = None
    output: str | None = None
    output_sha256: str | None = None
    quality_score: float | None = None
    blocked_by: list[str] = Field(default_factory=list)
    quality_pass: bool | None = None
    attempts: int = 0
    max_attempts: int = 3
    error: str | None = None
    escalation_count: int = 0


class Task(BaseModel):
    id: str
    description: str
    subtasks: list[SubTask] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: TaskStatus = TaskStatus.PENDING
    total_cost: float = 0.0
    total_tokens: int = 0


class TaskGraph(BaseModel):
    task: Task
    adjacency: dict[str, list[str]] = Field(default_factory=dict)

    def add_subtask(self, subtask: SubTask) -> None:
        self.task.subtasks.append(subtask)
        self.adjacency[subtask.id] = list(subtask.dependencies)

    def get_execution_order(self) -> list[list[SubTask]]:
        nodes = self.task.subtasks
        if not 1 <= len(nodes) <= 64:
            raise ValueError("invalid_node_count")
        ids = {s.id for s in nodes}
        if len(ids) != len(nodes):
            raise ValueError("duplicate_id")
        for node in nodes:
            if not node.description.strip() or not node.role.strip():
                raise ValueError("blank_description_or_role")
            if len(set(node.dependencies)) != len(node.dependencies):
                raise ValueError("duplicate_dependency")
            if not ids.issuperset(node.dependencies):
                raise ValueError("unknown_dependency")
        deps = {s.id: set(s.dependencies) for s in self.task.subtasks}
        remaining = {s.id for s in self.task.subtasks}
        layers: list[list[SubTask]] = []

        while remaining:
            ready = [s for s in nodes if s.id in remaining and not deps[s.id]]
            if not ready:
                msg = "dependency_cycle"
                raise ValueError(msg)
            layers.append(ready)
            ready_ids = {s.id for s in ready}
            remaining -= ready_ids
            for s in remaining:
                deps[s] -= ready_ids

        return layers

    def get_dependents(self, subtask_id: str) -> list[str]:
        return [s.id for s in self.task.subtasks if subtask_id in s.dependencies]
