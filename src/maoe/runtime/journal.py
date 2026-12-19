"""Single-writer execution journal. This is separate from legacy prediction snapshots."""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from maoe.config import RunConfig
from maoe.models.task import SubTask, Task, TaskGraph, TaskStatus


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


class Execution(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    version: Literal[1] = 1
    run_id: str = Field(default_factory=lambda: "run-" + uuid4().hex)
    goal: str
    config: RunConfig
    backend: Literal["orders", "ollama", "injected"]
    source: str = ""
    status: Literal["planning", "running", "paused", "completed", "failed"] = "planning"
    error: str | None = None
    nodes: list[SubTask] = Field(default_factory=list)
    calls: int = 0
    tokens: int = 0
    cost: float = 0.0
    usage_known: bool = True
    overrun: bool = False
    reserved: int = 0
    elapsed: float = 0.0
    events: list[dict[str, Any]] = Field(default_factory=list)

    def layers(self) -> list[list[SubTask]]:
        task = Task(id=self.run_id, description=self.goal, subtasks=self.nodes)
        return TaskGraph(task=task).get_execution_order()

    def final_output(self) -> str:
        dependencies = {d for s in self.nodes for d in s.dependencies}
        return "\n\n".join(s.output for s in self.nodes if s.id not in dependencies and s.output)


def _atomic(path: Path, text: str) -> None:
    # Write, flush and rename on the same filesystem. An interrupted write leaves
    # the previous checkpoint readable. Never follow a pre-existing temp symlink.
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


class Journal:
    def __init__(self, root: Path, run_id: str):
        if not re.fullmatch(r"run-[a-f0-9]{32}", run_id):
            raise ValueError("invalid_run_id")
        self.path = root / run_id

    @contextmanager
    def locked(self, *, create: bool):
        import fcntl

        if create:
            self.path.mkdir(mode=0o700, parents=True, exist_ok=False)
        fd = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("run_busy") from exc
            yield
        finally:
            os.close(fd)

    def save(self, state: Execution) -> None:
        payload = state.model_dump(mode="json")
        _atomic(
            self.path / "checkpoint.json",
            json.dumps(
                {"sha256": digest(json.dumps(payload, sort_keys=True)), "payload": payload},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )

    def artifact(self, node: SubTask) -> None:
        assert node.output is not None
        _atomic(self.path / f"node-{node.id}-{digest(node.id)[:8]}.txt", node.output)

    def publish(self, state: Execution) -> None:
        _atomic(self.path / "delivery.md", state.final_output())

    def load(self) -> Execution:
        snapshot = self.path / "checkpoint.json"
        if snapshot.is_symlink():
            raise ValueError("invalid_checkpoint")
        data = json.loads(snapshot.read_bytes())
        if not isinstance(data, dict):
            raise ValueError("invalid_checkpoint")
        state = Execution.model_validate(data.get("payload"))
        if state.run_id != self.path.name or digest(
            json.dumps(data["payload"], sort_keys=True)
        ) != data.get("sha256"):
            raise ValueError("checkpoint_mismatch")
        if state.nodes or state.status not in ("failed", "planning"):
            state.layers()
        for node in state.nodes:
            if node.status == TaskStatus.COMPLETED:
                path = self.path / f"node-{node.id}-{digest(node.id)[:8]}.txt"
                if (
                    not node.output
                    or digest(node.output) != node.output_sha256
                    or path.is_symlink()
                    or path.read_bytes() != node.output.encode()
                ):
                    raise ValueError("artifact_mismatch")
        if state.status == "completed":
            delivery = self.path / "delivery.md"
            if delivery.is_symlink() or delivery.read_bytes() != state.final_output().encode():
                raise ValueError("delivery_mismatch")
        return state
