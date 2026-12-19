from __future__ import annotations

from pathlib import Path

import pytest

from maoe.compiler import WorkflowCompiler
from maoe.experiments import (
    CandidateEvaluation,
    CandidateLab,
    EarlyStopper,
    ParetoSelector,
)
from maoe.models.capsule import RiskLevel
from maoe.models.workflow import CandidateWorkflow, GoalConstraints, GoalQuality, WorkflowVariant

ROOT = Path(__file__).resolve().parent.parent


def _evaluation(
    workflow_id: str,
    variant: WorkflowVariant,
    *,
    quality: float,
    cost: float,
    latency: float,
    tokens: int | None = 10,
    passed: bool | None = True,
    executed: list[str] | None = None,
    risk: RiskLevel = RiskLevel.LOW,
) -> CandidateEvaluation:
    return CandidateEvaluation(
        workflow_id=workflow_id,
        variant=variant,
        quality=quality,
        reliability=quality,
        cost=cost,
        tokens=tokens,
        latency_seconds=latency,
        risk=risk,
        passed=passed,
        evidence=["synthetic test fixture"],
        executed_node_ids=executed or ["node"],
    )


def test_pareto_selector_removes_dominated_candidate() -> None:
    economy = _evaluation(
        "economy",
        WorkflowVariant.ECONOMY,
        quality=0.80,
        cost=0.01,
        latency=10,
    )
    dominated = _evaluation(
        "dominated",
        WorkflowVariant.BALANCED,
        quality=0.75,
        cost=0.02,
        latency=12,
    )
    selection = ParetoSelector().select(
        [economy, dominated],
        GoalConstraints(),
        GoalQuality(minimum_score=0.7),
    )
    assert selection.frontier_workflow_ids == ["economy"]
    assert selection.recommended_workflow_id == "economy"


def test_candidate_lab_forecasts_all_variants_without_execution_or_reuse() -> None:
    compiled = WorkflowCompiler(ROOT).compile("实现 Python 登录功能并通过测试")
    result = CandidateLab().run(compiled)

    assert result.mode == result.selection.mode == "prediction"
    assert len(result.evaluations) == 3
    assert not result.stopped_early
    assert result.selection.recommended_workflow_id.startswith("wf-balanced-")
    assert not result.reused_node_ids
    for evaluation in result.evaluations:
        assert evaluation.passed is None
        assert not evaluation.executed_node_ids
        assert not evaluation.reused_node_ids
        assert not evaluation.evidence


def test_prediction_selector_filters_tokens_even_without_a_verdict() -> None:
    compiled = WorkflowCompiler(ROOT).compile("implement feature", token_budget=1)
    result = CandidateLab().run(compiled)
    assert result.selection.recommended_workflow_id is None
    assert result.selection.frontier_workflow_ids == []
    assert result.selection.rejected == {
        c.workflow_id: ["token_budget_exceeded"] for c in compiled.candidates
    }


def test_measured_failure_cannot_create_hits_in_another_variant() -> None:
    compiled = WorkflowCompiler(ROOT).compile("implement feature")
    calls = []

    def evaluate(candidate: CandidateWorkflow, cache: set[str]) -> CandidateEvaluation:
        assert not cache
        cache.update(candidate.shared_node_ids)
        calls.append(candidate.variant)
        return _evaluation(
            candidate.workflow_id,
            candidate.variant,
            quality=0.8,
            cost=0.001,
            latency=1,
            passed=candidate.variant != WorkflowVariant.ECONOMY,
            executed=list(candidate.dag.node_map()),
        )

    result = CandidateLab(evaluator=evaluate).run(compiled)
    assert calls == list(WorkflowVariant)
    assert result.mode == result.selection.mode == "measured"
    assert result.selection.rejected == {compiled.candidates[0].workflow_id: ["evaluation_failed"]}
    assert result.selection.recommended_workflow_id == compiled.candidates[1].workflow_id
    assert result.reused_node_ids == []
    assert all(not item.reused_node_ids for item in result.evaluations)


@pytest.mark.parametrize(
    ("attributes", "code"),
    [
        ({"tokens": 11}, "token_budget_exceeded"),
        ({"tokens": None}, "token_usage_unknown"),
        ({"quality": 0.2}, "minimum_quality_not_met"),
        ({"cost": 1.0}, "cost_budget_exceeded"),
        ({"latency": 901}, "deadline_exceeded"),
        ({"risk": RiskLevel.HIGH}, "risk_not_allowed"),
        ({"passed": False}, "evaluation_failed"),
        ({"passed": None}, "evaluation_pending"),
    ],
)
def test_measured_rejection_includes_reason(attributes, code) -> None:
    options = {"quality": 0.8, "cost": 0.1, "latency": 1, **attributes}
    item = _evaluation("one", WorkflowVariant.ECONOMY, **options)
    result = ParetoSelector().select([item], GoalConstraints(token_budget=10), GoalQuality())
    assert result.recommended_workflow_id is None
    assert result.rejected == {"one": [code]}


def test_callback_stops_on_unknown_usage_and_skips_oversized_predictions() -> None:
    compiler = WorkflowCompiler(ROOT)
    calls = []

    def evaluate(candidate: CandidateWorkflow, _: set[str]) -> CandidateEvaluation:
        calls.append(candidate.variant)
        return _evaluation(
            candidate.workflow_id,
            candidate.variant,
            quality=0.8,
            cost=0.001,
            latency=1,
            passed=False,
            tokens=None,
            executed=[candidate.dag.nodes[0].id],
        )

    lab = CandidateLab(evaluator=evaluate)
    infeasible = lab.run(compiler.compile("implement feature", token_budget=1))
    assert not calls and len(infeasible.skipped) == 3
    assert infeasible.selection.recommended_workflow_id is None
    stopped = lab.run(compiler.compile("implement feature"))
    assert calls == [WorkflowVariant.ECONOMY]
    assert stopped.stopped_early and stopped.stop_reason == "token usage unknown"
    assert stopped.selection.recommended_workflow_id is None


def test_no_cross_mode_ranking_or_unsupported_success_claims() -> None:
    prediction = CandidateEvaluation.from_prediction(
        WorkflowCompiler(ROOT).compile("feature").candidates[0]
    )
    measured = _evaluation("one", WorkflowVariant.ECONOMY, quality=0.8, cost=0.1, latency=1)
    with pytest.raises(ValueError, match="cannot compare"):
        ParetoSelector().select([prediction, measured], GoalConstraints(), GoalQuality())
    with pytest.raises(ValueError, match="predictions cannot claim"):
        CandidateEvaluation(**{**prediction.model_dump(), "passed": True})
    with pytest.raises(ValueError, match="evidence"):
        CandidateEvaluation(**{**measured.model_dump(), "evidence": []})
    with pytest.raises(ValueError, match="reused_node_ids"):
        CandidateEvaluation(**{**measured.model_dump(), "reused_node_ids": ["node"]})


def test_early_stopper_enforces_three_candidate_limit() -> None:
    stopper = EarlyStopper(maximum_candidates=3)
    compiled = WorkflowCompiler(ROOT).compile("实现 Python 功能并通过测试")
    completed = [
        _evaluation(str(index), WorkflowVariant.ECONOMY, quality=0.8, cost=0.01, latency=1)
        for index in range(3)
    ]
    decision = stopper.decide(compiled.goal_ir, completed, compiled.candidates)
    assert decision.stop
    assert decision.reason == "candidate limit reached"
