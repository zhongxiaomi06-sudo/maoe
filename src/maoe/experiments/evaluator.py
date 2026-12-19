from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, Field, StrictBool, model_validator

from maoe.models.capsule import RiskLevel
from maoe.models.workflow import (
    CandidateWorkflow,
    GoalConstraints,
    GoalQuality,
    WorkflowVariant,
    constraint_issues,
)

EvaluationMode = Literal["prediction", "measured"]


class CandidateEvaluation(BaseModel):
    """Values are either all estimates or all caller-supplied measurements."""

    mode: EvaluationMode = "measured"
    workflow_id: str
    variant: WorkflowVariant
    quality: float = Field(ge=0.0, le=1.0, strict=True)
    reliability: float = Field(ge=0.0, le=1.0, strict=True)
    cost: float = Field(ge=0.0, allow_inf_nan=False, strict=True)
    tokens: int | None = Field(default=None, ge=0, strict=True)
    latency_seconds: float = Field(ge=0.0, allow_inf_nan=False, strict=True)
    risk: RiskLevel
    passed: StrictBool | None = None
    executed_node_ids: list[str] = Field(default_factory=list)
    reused_node_ids: list[str] = Field(default_factory=list, max_length=0)
    evidence: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        if self.mode == "prediction":
            if self.passed is not None or self.executed_node_ids or self.evidence:
                raise ValueError("predictions cannot claim execution, evidence or a verdict")
        elif self.passed and (
            not self.executed_node_ids or not any(e.strip() for e in self.evidence)
        ):
            raise ValueError("measured success requires executed nodes and evidence")
        return self

    def rejection_codes(self, constraints: GoalConstraints, quality: GoalQuality) -> list[str]:
        issues = constraint_issues(
            constraints,
            quality,
            cost=self.cost,
            tokens=self.tokens,
            seconds=self.latency_seconds,
            score=self.quality,
            risk=self.risk,
        )
        codes = [issue.code for issue in issues]
        if self.mode == "measured" and self.passed is not True:
            codes.append("evaluation_failed" if self.passed is False else "evaluation_pending")
        return codes

    @classmethod
    def from_prediction(cls, candidate: CandidateWorkflow) -> CandidateEvaluation:
        return cls(
            mode="prediction",
            workflow_id=candidate.workflow_id,
            variant=candidate.variant,
            quality=candidate.predicted_quality,
            reliability=candidate.predicted_reliability,
            cost=candidate.estimated_cost,
            tokens=candidate.estimated_tokens,
            latency_seconds=candidate.estimated_seconds,
            risk=candidate.risk,
        )
