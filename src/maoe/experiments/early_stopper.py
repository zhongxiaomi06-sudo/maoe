from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel

from maoe.experiments.evaluator import CandidateEvaluation
from maoe.models.workflow import CandidateWorkflow, GoalIR


class EarlyStopDecision(BaseModel):
    stop: bool
    reason: str


class EarlyStopper:
    def __init__(self, maximum_candidates: int = 3, minimum_gain_per_cost: float = 1.0) -> None:
        if not 1 <= maximum_candidates <= 3:
            raise ValueError("maximum_candidates must be between 1 and 3")
        self.maximum_candidates = maximum_candidates
        self.minimum_gain_per_cost = minimum_gain_per_cost

    @staticmethod
    def remaining_limits(goal: GoalIR, completed: list[CandidateEvaluation]) -> GoalIR:
        constraints = goal.constraints
        known_tokens = [c.tokens for c in completed if c.tokens is not None]
        if len(known_tokens) != len(completed):
            raise ValueError("token usage unknown")
        cost = sum(Decimal(str(c.cost)) for c in completed)
        latency = sum(Decimal(str(c.latency_seconds)) for c in completed)
        remaining = constraints.model_copy(
            update={
                "budget": max(0.0, float(Decimal(str(constraints.budget)) - cost)),
                "token_budget": max(0, constraints.token_budget - sum(known_tokens)),
                "deadline_seconds": max(
                    0.0, float(Decimal(str(constraints.deadline_seconds)) - latency)
                ),
            }
        )
        return goal.model_copy(update={"constraints": remaining})

    def decide(
        self,
        goal: GoalIR,
        completed: list[CandidateEvaluation],
        remaining: list[CandidateWorkflow],
    ) -> EarlyStopDecision:
        if len(completed) >= self.maximum_candidates:
            return EarlyStopDecision(stop=True, reason="candidate limit reached")
        if any(item.mode != "measured" for item in completed):
            raise ValueError("only measured attempts consume an experiment budget")
        if any(item.tokens is None for item in completed):
            return EarlyStopDecision(stop=True, reason="token usage unknown")
        if not remaining:
            return EarlyStopDecision(stop=True, reason="no candidates remain")

        limits = self.remaining_limits(goal, completed)
        affordable = [item for item in remaining if not item.violations(limits)]
        if not affordable:
            return EarlyStopDecision(
                stop=True, reason="remaining candidates violate residual constraints"
            )
        passing = [
            item for item in completed if not item.rejection_codes(goal.constraints, goal.quality)
        ]
        if not passing:
            return EarlyStopDecision(stop=False, reason="quality threshold has not been reached")

        best = max(passing, key=lambda item: item.quality)
        gains = [
            max(candidate.predicted_quality - best.quality, 0.0)
            / max(candidate.estimated_cost, 1e-9)
            for candidate in affordable
        ]
        if max(gains, default=0.0) < self.minimum_gain_per_cost:
            return EarlyStopDecision(
                stop=True,
                reason="expected quality gain is lower than incremental cost threshold",
            )
        return EarlyStopDecision(
            stop=False, reason="a remaining candidate has useful expected gain"
        )
