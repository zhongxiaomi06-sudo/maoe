from __future__ import annotations

import asyncio
import json
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from maoe.config import RunConfig
from maoe.evaluator import ComplexityEval
from maoe.llm import LLMClient
from maoe.models.routing import DEFAULT_MODELS, ModelTier
from maoe.models.task import SubTask, TaskStatus
from maoe.orchestrator import orders
from maoe.orchestrator.budget import CallBudget, RunError
from maoe.orchestrator.scheduler import dispatch
from maoe.parser import TaskParser
from maoe.quality import QualityGate, SubtaskExecutor
from maoe.router import ModelRouter
from maoe.runtime.journal import Execution, Journal, digest
from maoe.runtime.redaction import redact


class NodeResult(BaseModel):
    id: str
    status: TaskStatus
    description: str = ""
    role: str = "worker"
    dependencies: list[str] = Field(default_factory=list)
    blocked_by: list[str] = Field(default_factory=list)
    model: str | None = None
    tier: str | None = None
    complexity: str | None = None
    attempts: int = 0
    escalation_count: int = 0
    quality_score: float | None = None
    quality_passed: bool | None = None
    output: str | None = None
    output_sha256: str | None = None
    error: str | None = None

    def __getitem__(self, key: str):
        return getattr(self, key)


class EngineResult(BaseModel):
    task_id: str
    description: str
    subtask_count: int
    completed_count: int
    failed_count: int
    blocked_count: int = 0
    total_cost: float
    total_tokens: int
    usage_known: bool = True
    calls: int = 0
    status: str
    subtask_results: list[NodeResult] = Field(default_factory=list)
    mode: str = "orders"
    cost_basis: str = "no_provider_fees"
    output: str = ""
    artifact: str | None = None
    error: str | None = None
    elapsed_seconds: float = 0
    events: list[dict] = Field(default_factory=list)
    config: RunConfig = Field(default_factory=RunConfig)
    external_tools_executed: bool = False

    @classmethod
    def read(cls, state: Execution, journal: Journal | None) -> EngineResult:
        nodes = state.nodes
        finished = state.status == "completed"
        return cls(
            task_id=state.run_id,
            description=state.goal,
            subtask_count=len(nodes),
            completed_count=sum(n.status == TaskStatus.COMPLETED for n in nodes),
            failed_count=sum(n.status == TaskStatus.FAILED for n in nodes),
            blocked_count=sum(n.status == TaskStatus.BLOCKED for n in nodes),
            total_cost=state.cost,
            total_tokens=state.tokens,
            usage_known=state.usage_known,
            cost_basis="injected_units" if state.backend == "injected" else "no_provider_fees",
            calls=state.calls,
            status=state.status,
            mode=state.backend,
            subtask_results=[
                NodeResult(
                    **n.model_dump(),
                    model=n.assigned_model,
                    tier=n.assigned_tier,
                    complexity=n.complexity_level,
                    quality_passed=n.quality_pass,
                )
                for n in nodes
            ],
            output=state.final_output() if finished else "",
            artifact=str(journal.path / "delivery.md") if journal and finished else None,
            error=state.error,
            elapsed_seconds=state.elapsed,
            events=state.events,
            config=state.config,
        )


class MAOEEngine:
    """The library is in-memory unless runs_dir is supplied. CLI runs persist by default."""

    def __init__(
        self, config: RunConfig | None = None, *, client: Any = None, runs_dir: Path | None = None
    ):
        self.config = config or RunConfig()
        self.client = client
        self.runs_dir = runs_dir

    async def run(
        self, description: str, *, source: str = "", stop_after: int | None = None
    ) -> EngineResult:
        backend = (
            "injected" if self.client is not None else ("ollama" if self.config.model else "orders")
        )
        s = Execution(goal=description.strip(), config=self.config, source=source, backend=backend)
        journal = Journal(self.runs_dir, s.run_id) if self.runs_dir is not None else None
        with journal.locked(create=True) if journal else nullcontext():
            return await self._execute(s, journal, stop_after)

    async def resume(self, run_id: str, *, stop_after: int | None = None) -> EngineResult:
        if self.runs_dir is None:
            raise ValueError("runs_dir_required")
        journal = Journal(self.runs_dir, run_id)
        with journal.locked(create=False):
            state = journal.load()
            if state.status in {"completed", "failed"}:
                return EngineResult.read(state, journal)
            if state.backend == "injected":
                raise ValueError("injected_client_not_replayable")
            if (
                state.reserved
                or not state.usage_known
                or state.overrun
                or state.status == "planning"
            ):
                raise ValueError("unresolved_call_or_plan")
            for node in state.nodes:
                if node.status == TaskStatus.RUNNING:
                    if state.backend == "ollama" and any(
                        e["type"] == "call_reserved" and e["node_id"] == node.id
                        for e in state.events
                    ):
                        raise ValueError("interrupted_model_node")
                    node.status = TaskStatus.PENDING
            return await self._execute(state, journal, stop_after)

    async def _execute(
        self, state: Execution, journal: Journal | None, stop_after: int | None
    ) -> EngineResult:
        if stop_after is not None and stop_after < 1:
            raise ValueError("invalid_stop_after")
        local = LLMClient(port=state.config.port) if state.backend == "ollama" else None
        try:
            return await _Session(state, journal, local or self.client).execute(stop_after)
        finally:
            if local is not None:
                await local.close()

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()


class _Session:
    def __init__(self, state: Execution, journal: Journal | None, client: Any):
        self.state = state
        self.config = state.config
        self.journal = journal
        self.clock = time.monotonic() - state.elapsed
        self.budget = CallBudget(state, client, self.record, self.check_time)
        self.primary = self.config.model or DEFAULT_MODELS[0].name
        self.router = ModelRouter()

    def record(self, event: str, **payload) -> None:
        s = self.state
        s.elapsed = time.monotonic() - self.clock
        s.events.append(
            {"sequence": len(s.events) + 1, "type": event, "elapsed_seconds": s.elapsed, **payload}
        )
        if self.journal:
            self.journal.save(s)

    async def execute(self, stop_after: int | None) -> EngineResult:
        s = self.state
        try:
            async with asyncio.timeout_at(
                asyncio.get_running_loop().time() + self.config.deadline_seconds - s.elapsed
            ):
                self.check_time()
                if s.status == "planning":
                    await self.plan()
                    s.status = "running"
                    self.record("planned", node_ids=[n.id for n in s.nodes])
                else:
                    s.status = "running"
                    self.record("resumed")
                await dispatch(s, self.worker, self.record, stop_after)
                self.check_time()
                if s.status == "completed" and self.journal:
                    self.journal.publish(s)
        except asyncio.CancelledError:
            s.status = "paused" if s.nodes and s.usage_known else "failed"
            if s.status == "failed":
                s.error = "cancelled"
            self.record("cancelled")
            raise
        except TimeoutError:
            s.status, s.error = "failed", "deadline_exceeded"
        except RunError as exc:
            s.status, s.error = "failed", str(exc)
        except (ValidationError, ValueError):
            s.status, s.error = "failed", "invalid_plan"
        except OSError:
            raise
        except Exception as exc:
            s.status, s.error = "failed", "engine_error:" + type(exc).__name__
        if s.status == "failed":
            for node in s.nodes:
                if node.status in (TaskStatus.PENDING, TaskStatus.RUNNING):
                    node.status = TaskStatus.FAILED
                    node.error = s.error
        self.record(s.status, error=s.error)
        return EngineResult.read(s, self.journal)

    def check_time(self):
        if time.monotonic() - self.clock >= self.config.deadline_seconds:
            raise RunError("deadline_exceeded")

    async def plan(self):
        s = self.state
        if len(s.source.encode()) > 262_144:
            s.source = ""
            s.goal = redact(s.goal)
            raise RunError("input_too_large")
        if redact(s.goal) != s.goal or redact(s.source) != s.source:
            s.goal, s.source = "[REDACTED]", ""
            raise RunError("sensitive_input")
        if not s.goal:
            raise RunError("empty_goal")
        if s.backend == "orders":
            if s.goal == "demo" and not s.source:
                s.source = json.dumps(orders.DEMO)
            elif s.goal not in ("orders", "订单对账") or not s.source:
                raise RunError("use_demo_orders_or_local_model")
            s.nodes = orders.plan()
        else:
            if s.source:
                raise RunError("source_requires_orders")
            parsed = await TaskParser(self.budget.bind("plan"), self.primary).parse(s.goal)
            for node in parsed.task.subtasks:
                values = [node.id, node.description, node.role, *node.dependencies]
                if redact(values) != values:
                    raise RunError("sensitive_plan")
            s.nodes = parsed.task.subtasks
        try:
            s.layers()
        except ValueError as exc:
            s.nodes = []
            raise RunError(str(exc)) from exc
        for node in s.nodes:
            node.max_attempts = self.config.max_attempts

    async def worker(self, node: SubTask, inputs: dict[str, str]):
        try:
            self.check_time()
            context = json.dumps(inputs, ensure_ascii=False)
            if len(context.encode()) > self.config.context_bytes:
                raise RunError("context_too_large")
            if self.state.backend == "orders":
                node.attempts = 1
                output = orders.compute(node.id, inputs, self.state.source if not inputs else "")
                if node.id in {"validate", "report"}:
                    node.quality_pass = True
            else:
                output = await self.generate(node, context)
            self.check_time()
            if redact(output) != output:
                raise RunError("sensitive_output")
            node.output = output
            node.output_sha256 = digest(output)
            if self.journal:
                self.journal.artifact(node)
            node.status = TaskStatus.COMPLETED
        except RunError as exc:
            node.error = str(exc)
        except ValidationError:
            node.error = "invalid_input"
        except ValueError:
            node.error = "invalid_orders" if self.state.backend == "orders" else "invalid_response"
        except Exception as exc:
            node.error = "worker_error:" + type(exc).__name__
        if node.error:
            node.status = TaskStatus.FAILED
            node.output, node.output_sha256 = None, None
        self.record(
            "node_finished",
            node_id=node.id,
            status=node.status.value,
            error=node.error,
            sha256=node.output_sha256,
        )

    def model_for(self, route) -> str:
        if not self.config.model:
            return route.assigned_model
        if route.assigned_tier != ModelTier.FAST and self.config.strong_model:
            return self.config.strong_model
        return self.config.model

    async def generate(self, node: SubTask, context: str) -> str:
        cfg = self.config
        analyzer = ComplexityEval(self.budget.bind("complexity", node.id), self.primary)
        score = await analyzer.evaluate(node.description)
        node.complexity_level, node.complexity_score = score.label, score.score
        route = self.router.route(node.id, score.level, force_tier=cfg.force_tier)

        def on_dispatch(model: str):
            if node.assigned_model and node.assigned_model != model:
                node.escalation_count += 1
            node.attempts += 1
            node.assigned_model = model
            node.assigned_tier = route.assigned_tier.value
            self.state.events.append(
                {
                    "sequence": len(self.state.events) + 1,
                    "type": "attempt",
                    "node_id": node.id,
                    "attempt": node.attempts,
                    "model": model,
                    "tier": node.assigned_tier,
                    "elapsed_seconds": self.state.elapsed,
                }
            )

        executor = SubtaskExecutor(self.budget.bind("execute", node.id, on_dispatch=on_dispatch))
        gate = QualityGate(self.budget.bind("quality", node.id), cfg.quality_model or self.primary)
        feedback = ""
        while node.attempts < node.max_attempts:
            try:
                output = await executor.execute(
                    description=node.description,
                    model=self.model_for(route),
                    dep_context=context,
                    max_tokens=cfg.max_output_tokens,
                    role=node.role,
                    feedback=feedback,
                )
                if redact(output) != output:
                    raise RunError("sensitive_output")
                if not output.strip():
                    raise RunError("empty_output")
                if not cfg.enable_quality_gate:
                    return output
                verdict = await gate.check(node.description, output)
            except (ConnectionError, TimeoutError) as exc:
                if node.attempts == node.max_attempts or not self.state.usage_known:
                    raise RunError("transport_error") from exc
                self.record("retry", node_id=node.id, reason="transport_error")
                await asyncio.sleep(0.05 * 2 ** (node.attempts - 1))
                continue
            node.quality_score = verdict.score
            node.quality_pass = verdict.passed and verdict.score >= cfg.minimum_score
            self.record("quality", node_id=node.id, score=verdict.score, passed=node.quality_pass)
            if node.quality_pass:
                return output
            feedback = redact(" ".join([verdict.reasoning, *verdict.issues]))[:800]
            if node.attempts < node.max_attempts:
                higher = self.router.escalate(route) if cfg.enable_escalation else None
                if higher and self.model_for(higher) != node.assigned_model:
                    route = higher
                self.record(
                    "retry",
                    node_id=node.id,
                    reason="quality_failed",
                    next_model=self.model_for(route),
                )
        raise RunError("quality_failed")
