from __future__ import annotations

from pydantic import BaseModel, Field

from maoe.experiments.evaluator import CandidateEvaluation, EvaluationMode
from maoe.models.workflow import GoalConstraints, GoalQuality, WorkflowVariant


class ParetoSelection(BaseModel):
    mode: EvaluationMode
    recommended_workflow_id: str | None
    frontier_workflow_ids: list[str]
    rejected: dict[str, list[str]] = Field(default_factory=dict)
    reason: str


class ParetoSelector:
    def select(
        self,
        evaluations: list[CandidateEvaluation],
        constraints: GoalConstraints,
        quality: GoalQuality,
        preferred_variant: WorkflowVariant | None = WorkflowVariant.BALANCED,
        *,
        mode: EvaluationMode | None = None,
    ) -> ParetoSelection:
        mode = mode or (evaluations[0].mode if evaluations else "prediction")
        if any(item.mode != mode for item in evaluations):
            raise ValueError("cannot compare predictions and measurements together")
        if len({item.workflow_id for item in evaluations}) != len(evaluations):
            raise ValueError("duplicate workflow ID")

        feasible: list[CandidateEvaluation] = []
        rejected: dict[str, list[str]] = {}
        for evaluation in evaluations:
            reasons = evaluation.rejection_codes(constraints, quality)
            if reasons:
                rejected[evaluation.workflow_id] = reasons
            else:
                feasible.append(evaluation)
        if not feasible:
            return ParetoSelection(
                mode=mode,
                recommended_workflow_id=None,
                frontier_workflow_ids=[],
                rejected=rejected,
                reason="no candidate satisfies hard constraints",
            )

        frontier = [
            candidate
            for candidate in feasible
            if not any(
                self._dominates(other, candidate)
                for other in feasible
                if other.workflow_id != candidate.workflow_id
            )
        ]
        preferred = next(
            (candidate for candidate in frontier if candidate.variant == preferred_variant),
            None,
        )
        recommended = preferred or max(
            frontier,
            key=lambda item: (
                item.quality,
                item.reliability,
                -item.cost,
                -item.tokens,
                -item.latency_seconds,
                -item.risk.value,
            ),
        )
        return ParetoSelection(
            mode=mode,
            recommended_workflow_id=recommended.workflow_id,
            frontier_workflow_ids=sorted(item.workflow_id for item in frontier),
            rejected=rejected,
            reason=(
                f"selected {recommended.variant.value} from {len(frontier)} Pareto-optimal "
                "candidate(s) after hard-constraint filtering"
            ),
        )

    @staticmethod
    def _dominates(left: CandidateEvaluation, right: CandidateEvaluation) -> bool:
        no_worse = (
            left.quality >= right.quality
            and left.reliability >= right.reliability
            and left.cost <= right.cost
            and left.tokens <= right.tokens
            and left.latency_seconds <= right.latency_seconds
            and left.risk <= right.risk
        )
        strictly_better = (
            left.quality > right.quality
            or left.reliability > right.reliability
            or left.cost < right.cost
            or left.tokens < right.tokens
            or left.latency_seconds < right.latency_seconds
            or left.risk < right.risk
        )
        return no_worse and strictly_better
