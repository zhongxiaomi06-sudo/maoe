from __future__ import annotations

import json
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, Field, computed_field, field_validator

from maoe.models.capsule import RiskLevel


class WorkflowVariant(StrEnum):
    ECONOMY = "economy"
    BALANCED = "balanced"
    QUALITY = "quality"


class GoalConstraints(BaseModel):
    budget: float = Field(default=0.5, ge=0.0, allow_inf_nan=False)
    token_budget: int = Field(default=100_000, ge=0, strict=True)
    deadline_seconds: float = Field(default=900.0, ge=0.0, allow_inf_nan=False)
    network_write: bool = False
    allowed_risk: RiskLevel = RiskLevel.MEDIUM


class GoalQuality(BaseModel):
    minimum_score: float = Field(default=0.75, ge=0.0, le=1.0)
    tests_pass: bool = True
    security_high_findings: int | None = Field(default=None, ge=0)


class GoalIR(BaseModel):
    goal: str = Field(min_length=1)
    deliverables: list[str] = Field(min_length=1)
    constraints: GoalConstraints = Field(default_factory=GoalConstraints)
    quality: GoalQuality = Field(default_factory=GoalQuality)
    environment_capabilities: list[str] = Field(default_factory=list)
    language: str = "python"
    task_type: str = "feature"
    acceptance_criteria: list[str] = Field(default_factory=list)

    @field_validator("goal")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("goal cannot be blank")
        return value

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return sha256(payload.encode()).hexdigest()


class CapabilityNode(BaseModel):
    id: str
    capability: str
    required_by: list[str] = Field(default_factory=list)
    satisfied_by_environment: bool = False


class CapabilityEdge(BaseModel):
    source: str
    target: str
    skill_id: str | None = None


class CapabilityGraph(BaseModel):
    nodes: list[CapabilityNode] = Field(default_factory=list)
    edges: list[CapabilityEdge] = Field(default_factory=list)
    required_outputs: list[str] = Field(default_factory=list)


class WorkflowNode(BaseModel):
    id: str
    skill_id: str
    skill_version: str
    agent: str
    model_tier: str
    dependencies: list[str] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)
    provides: list[str] = Field(default_factory=list)
    validators: list[str] = Field(default_factory=list)
    rollback: str | None = None
    expected_tokens: int = Field(default=0, ge=0)
    expected_seconds: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    expected_cost: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    risk: RiskLevel = RiskLevel.LOW
    writes: list[str] = Field(default_factory=list)
    reusable: bool = False


class WorkflowDAG(BaseModel):
    nodes: list[WorkflowNode]

    def node_map(self) -> dict[str, WorkflowNode]:
        return {node.id: node for node in self.nodes}

    def layers(self) -> list[list[str]]:
        lookup = self.node_map()
        remaining = set(lookup)
        dependencies = {node.id: set(node.dependencies) for node in self.nodes}
        layers: list[list[str]] = []
        while remaining:
            ready = sorted(node_id for node_id in remaining if not dependencies[node_id])
            if not ready:
                raise ValueError("workflow contains a cycle")
            layers.append(ready)
            remaining -= set(ready)
            for node_id in remaining:
                dependencies[node_id] -= set(ready)
        return layers


class CompileIssue(BaseModel):
    code: str
    message: str
    variant: WorkflowVariant | None = None
    category: Literal["constraint", "structure"] = "structure"
    node_id: str | None = None
    capability: str | None = None


def constraint_issues(
    constraints: GoalConstraints,
    quality: GoalQuality,
    *,
    cost: float,
    tokens: int | None,
    seconds: float,
    score: float,
    risk: RiskLevel,
) -> list[CompileIssue]:
    """Same hard limits for static forecasts and separately supplied measurements."""
    issues = []

    def reject(code: str, message: str) -> None:
        issues.append(CompileIssue(code=code, message=message, category="constraint"))

    if cost > constraints.budget:
        reject("cost_budget_exceeded", f"cost {cost} exceeds budget {constraints.budget}")
    if tokens is None:
        reject("token_usage_unknown", "token usage is unknown")
    elif tokens > constraints.token_budget:
        reject("token_budget_exceeded", f"tokens {tokens} exceed budget {constraints.token_budget}")
    if seconds > constraints.deadline_seconds:
        reject("deadline_exceeded", f"latency {seconds}s exceeds {constraints.deadline_seconds}s")
    if score < quality.minimum_score:
        reject("minimum_quality_not_met", f"quality {score} is below {quality.minimum_score}")
    if risk > constraints.allowed_risk:
        reject("risk_not_allowed", f"risk {risk.name} exceeds {constraints.allowed_risk.name}")
    return issues


class WorkflowEstimate(BaseModel):
    estimated_cost: float = Field(ge=0, allow_inf_nan=False)
    estimated_tokens: int = Field(ge=0)
    estimated_seconds: float = Field(ge=0, allow_inf_nan=False)
    predicted_quality: float = Field(ge=0, le=1)
    predicted_reliability: float = Field(ge=0, le=1)
    risk: RiskLevel

    def violations(self, goal: GoalIR) -> list[CompileIssue]:
        return constraint_issues(
            goal.constraints,
            goal.quality,
            cost=self.estimated_cost,
            tokens=self.estimated_tokens,
            seconds=self.estimated_seconds,
            score=self.predicted_quality,
            risk=self.risk,
        )


class CandidateWorkflow(WorkflowEstimate):
    variant: WorkflowVariant
    workflow_id: str
    dag: WorkflowDAG
    risks: list[str] = Field(default_factory=list)
    # Overlap of DAG definitions only. No artifacts have been produced.
    shared_node_ids: list[str] = Field(default_factory=list)
    rationale: list[str] = Field(default_factory=list)


def _digest(payload: dict) -> str:
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class CompileResult(BaseModel):
    schema_version: Literal["2.0.0"] = "2.0.0"
    mode: Literal["prediction"] = "prediction"
    goal_ir: GoalIR
    capability_graph: CapabilityGraph
    candidates: list[CandidateWorkflow]
    recommendation: WorkflowVariant | None
    issues: list[CompileIssue] = Field(default_factory=list)
    lock_digest: str

    @computed_field
    @property
    def feasible(self) -> bool:
        return self.recommendation is not None

    @classmethod
    def build(
        cls,
        goal: GoalIR,
        graph: CapabilityGraph,
        candidates: list[CandidateWorkflow],
        structural_issues: list[CompileIssue],
    ) -> CompileResult:
        issues = list(structural_issues)
        eligible = set()
        for candidate in candidates:
            violations = candidate.violations(goal)
            if violations:
                issues.extend(
                    issue.model_copy(update={"variant": candidate.variant}) for issue in violations
                )
            else:
                eligible.add(candidate.variant)
        preference = (WorkflowVariant.BALANCED, WorkflowVariant.ECONOMY, WorkflowVariant.QUALITY)
        result = cls(
            goal_ir=goal,
            capability_graph=graph,
            candidates=candidates,
            recommendation=next((v for v in preference if v in eligible), None),
            issues=issues,
            lock_digest="",
        )
        result.lock_digest = _digest(result.model_dump(mode="json", exclude={"lock_digest"}))
        return result

    def lock_payload(self) -> dict:
        payload = self.model_dump(mode="json", exclude={"lock_digest"})
        if _digest(payload) != self.lock_digest:
            raise ValueError("workflow lock digest mismatch")
        return {**payload, "lock_digest": self.lock_digest}

    @classmethod
    def from_lock_payload(cls, payload: dict) -> CompileResult:
        """Read v2 or migrate verified v1 predictions, rechecking historical recommendations."""
        if not isinstance(payload, dict):
            raise ValueError("expected a workflow lock object")
        data = dict(payload)
        digest = data.pop("lock_digest", None)
        version = data.get("schema_version")
        if version == "1.0.0":
            # The original digest covered only the four fields left after these pops.
            data.pop("schema_version")
            if data.pop("issues", []):
                raise ValueError("legacy issues were not covered by the workflow digest")
        elif version != "2.0.0":
            raise ValueError("unsupported workflow lock version")
        if _digest(data) != digest:
            raise ValueError("workflow lock digest mismatch")
        parsed = cls.model_validate({**data, "lock_digest": digest})
        if version == "1.0.0":
            for candidate in parsed.candidates:
                for node in candidate.dag.nodes:
                    node.reusable = False
            return cls.build(parsed.goal_ir, parsed.capability_graph, parsed.candidates, [])
        # Reject unknown, missing or coerced fields that would change the digest.
        parsed.lock_payload()
        return parsed
