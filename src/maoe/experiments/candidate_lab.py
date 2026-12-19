from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

from maoe.experiments.early_stopper import EarlyStopper
from maoe.experiments.evaluator import CandidateEvaluation, EvaluationMode
from maoe.experiments.pareto_selector import ParetoSelection, ParetoSelector
from maoe.models.workflow import CandidateWorkflow, CompileResult

EvaluationFunction = Callable[[CandidateWorkflow, set[str]], CandidateEvaluation]


class ExperimentResult(BaseModel):
    mode: EvaluationMode
    evaluations: list[CandidateEvaluation]
    selection: ParetoSelection
    stopped_early: bool = False
    stop_reason: str = ""
    skipped: dict[str, list[str]] = Field(default_factory=dict)
    reused_node_ids: list[str] = Field(default_factory=list, max_length=0)


class CandidateLab:
    """Forecast by default. An injected evaluator owns execution and metering.

    No artifact store exists here, so each callback receives an empty cache.
    Shared node names alone cannot establish a hit across model tiers.
    """

    def __init__(
        self,
        evaluator: EvaluationFunction | None = None,
        early_stopper: EarlyStopper | None = None,
        selector: ParetoSelector | None = None,
    ) -> None:
        self._evaluator = evaluator
        self._early_stopper = early_stopper or EarlyStopper()
        self._selector = selector or ParetoSelector()

    def run(self, compiled: CompileResult) -> ExperimentResult:
        compiled.lock_payload()  # Detect edits to the plan before invoking callbacks.
        goal = compiled.goal_ir
        mode: EvaluationMode = "measured" if self._evaluator is not None else "prediction"
        ordered = sorted(
            compiled.candidates,
            key=lambda item: (item.estimated_cost, item.variant.value),
        )
        completed: list[CandidateEvaluation] = []
        skipped: dict[str, list[str]] = {}
        stop_reason = ""

        for index, candidate in enumerate(ordered):
            if self._evaluator is None:
                completed.append(CandidateEvaluation.from_prediction(candidate))
                continue
            limits = self._early_stopper.remaining_limits(goal, completed)
            violations = candidate.violations(limits)
            if violations:
                skipped[candidate.workflow_id] = [issue.code for issue in violations]
                continue

            evaluation = self._evaluator(candidate.model_copy(deep=True), set())
            if (
                evaluation.mode != mode
                or evaluation.workflow_id != candidate.workflow_id
                or evaluation.variant != candidate.variant
            ):
                raise ValueError("evaluator did not return measurements for this candidate")
            actual = set(evaluation.executed_node_ids)
            expected = set(candidate.dag.node_map())
            if not actual <= expected or (evaluation.passed and actual != expected):
                raise ValueError("executed nodes do not match the candidate")
            completed.append(evaluation)
            remaining = ordered[index + 1 :]
            if remaining:
                decision = self._early_stopper.decide(goal, completed, remaining)
                if decision.stop:
                    stop_reason = decision.reason
                    skipped.update({c.workflow_id: [stop_reason] for c in remaining})
                    break

        selection = self._selector.select(
            completed,
            goal.constraints,
            goal.quality,
            preferred_variant=compiled.recommendation,
            mode=mode,
        )
        return ExperimentResult(
            mode=mode,
            evaluations=completed,
            selection=selection,
            stopped_early=bool(stop_reason),
            stop_reason=stop_reason,
            skipped=skipped,
        )
