from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest

from maoe.compiler import WorkflowCompiler, WorkflowTypeChecker
from maoe.models.capsule import (
    CapabilityContract,
    CertificationLevel,
    EffectSpec,
    QualitySpec,
    RiskLevel,
    SkillCapsule,
)
from maoe.models.workflow import CompileResult, GoalIR, WorkflowDAG, WorkflowNode, WorkflowVariant
from maoe.registry import SkillRegistry

ROOT = Path(__file__).resolve().parent.parent


def _capsule(
    skill_id: str,
    provides: list[str],
    requires: list[str] | None = None,
    schemas: dict[str, str] | None = None,
    writes: list[str] | None = None,
) -> SkillCapsule:
    return SkillCapsule(
        id=skill_id,
        version="1.0.0",
        description=f"Capsule {skill_id}",
        capabilities=CapabilityContract(
            provides=provides,
            requires=requires or [],
            schemas=schemas or {},
        ),
        effects=EffectSpec(writes=writes or []),
        quality=QualitySpec(validators=["valid"]),
        certification=CertificationLevel.VERIFIED,
    )


def _node(capsule: SkillCapsule, dependencies: list[str] | None = None) -> WorkflowNode:
    return WorkflowNode(
        id=capsule.id,
        skill_id=capsule.id,
        skill_version=capsule.version,
        agent="code-agent",
        model_tier="fast",
        dependencies=dependencies or [],
        requires=capsule.capabilities.requires,
        provides=capsule.capabilities.provides,
        validators=capsule.quality.validators,
        writes=capsule.effects.writes,
    )


def test_compiler_emits_three_distinct_deterministic_candidates() -> None:
    compiler = WorkflowCompiler(ROOT)
    first = compiler.compile("为 FastAPI 项目增加 JWT 登录并通过测试")
    second = compiler.compile("为 FastAPI 项目增加 JWT 登录并通过测试")

    assert len(first.candidates) == 3
    assert {candidate.variant for candidate in first.candidates} == set(WorkflowVariant)
    assert first.lock_digest == second.lock_digest
    assert [candidate.workflow_id for candidate in first.candidates] == [
        candidate.workflow_id for candidate in second.candidates
    ]
    assert first.recommendation == WorkflowVariant.BALANCED
    assert all(
        "planning.task-decomposition" in candidate.shared_node_ids for candidate in first.candidates
    )
    assert len({len(candidate.dag.nodes) for candidate in first.candidates}) == 3


def test_compiler_rejects_missing_capability() -> None:
    registry = SkillRegistry(ROOT)
    compiler = WorkflowCompiler(ROOT, registry=registry)
    result = compiler.compile("实现一个 Python 功能")
    assert result.candidates == []
    assert not result.feasible and result.recommendation is None
    assert {issue.variant for issue in result.issues} == set(WorkflowVariant)
    assert all(issue.category == "structure" for issue in result.issues)
    assert all(issue.code == "capability_gap" for issue in result.issues)


def test_structural_failure_and_budget_failure_do_not_discard_valid_variant() -> None:
    compiler = WorkflowCompiler(ROOT)
    review = compiler.registry.search("review.report")[0]
    compiler.registry.revoke(review.skill_id, review.version)
    result = compiler.compile("implement a Python feature", budget=0.01)
    assert result.recommendation == WorkflowVariant.ECONOMY
    assert {c.variant for c in result.candidates} == {"economy", "balanced"}
    assert {(i.variant, i.category, i.code) for i in result.issues} == {
        ("quality", "structure", "capability_gap"),
        ("balanced", "constraint", "cost_budget_exceeded"),
    }


def test_non_finite_resource_estimate_only_invalidates_the_affected_variant() -> None:
    compiler = WorkflowCompiler(ROOT)
    review = compiler.registry.search("review.report")[0]
    compiler.registry.get(review.skill_id, review.version).resources.expected_seconds = float("inf")
    result = compiler.compile("implement a Python feature")
    assert result.recommendation == WorkflowVariant.BALANCED
    assert [(i.variant, i.code) for i in result.issues] == [("quality", "invalid_estimate")]


@pytest.mark.parametrize(
    ("options", "code"),
    [
        ({"deadline_seconds": 1}, "deadline_exceeded"),
        ({"token_budget": 1}, "token_budget_exceeded"),
        ({"budget": 0}, "cost_budget_exceeded"),
        ({"minimum_quality": 1}, "minimum_quality_not_met"),
        ({"allowed_risk": RiskLevel.LOW}, "risk_not_allowed"),
    ],
)
def test_no_feasible_variant_keeps_estimates_and_reasons(options, code) -> None:
    compiler = WorkflowCompiler(ROOT)
    result = compiler.compile("implement a Python feature", **options)
    assert not result.feasible and result.recommendation is None
    assert len(result.candidates) == 3
    assert {(i.variant, i.code) for i in result.issues} == {(v, code) for v in WorkflowVariant}
    assert all(i.category == "constraint" for i in result.issues)
    assert (
        result.lock_digest == compiler.compile("implement a Python feature", **options).lock_digest
    )
    assert result.lock_digest != compiler.compile("implement a Python feature").lock_digest


def test_exact_capsule_limits_are_inclusive() -> None:
    compiler = WorkflowCompiler(ROOT)
    goal = "implement a Python feature"
    economy = compiler.compile(goal).candidates[0]
    result = compiler.compile(
        goal,
        budget=economy.estimated_cost,
        token_budget=economy.estimated_tokens,
        deadline_seconds=economy.estimated_seconds,
        minimum_quality=economy.predicted_quality,
        allowed_risk=economy.risk,
    )
    assert result.recommendation == WorkflowVariant.ECONOMY
    assert all(i.variant != WorkflowVariant.ECONOMY for i in result.issues)


def test_workflow_lock_signs_issues_and_mode(tmp_path: Path) -> None:
    compiler = WorkflowCompiler(ROOT)
    result = compiler.compile("implement a Python feature", token_budget=1)
    path = compiler.write_lockfile(result, tmp_path / "plan.json")
    assert compiler.read_lockfile(path) == result
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "2.0.0"
    assert payload["mode"] == "prediction"
    assert payload["recommendation"] is None and not payload["feasible"]
    for field, replacement in [("issues", []), ("recommendation", "economy"), ("mode", "measured")]:
        with pytest.raises(ValueError, match="digest mismatch"):
            CompileResult.from_lock_payload({**payload, field: replacement})
    with pytest.raises(ValueError, match="unsupported"):
        CompileResult.from_lock_payload({**payload, "schema_version": "3.0.0"})


def test_legacy_lock_rechecks_constraints_instead_of_preserving_invalid_fallback() -> None:
    result = WorkflowCompiler(ROOT).compile("implement a Python feature", deadline_seconds=1)
    unsigned = result.model_dump(mode="json", include={"goal_ir", "capability_graph", "candidates"})
    unsigned["recommendation"] = "economy"
    for candidate in unsigned["candidates"]:
        for node in candidate["dag"]["nodes"]:
            node["reusable"] = True
    digest = sha256(
        json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    payload = {**unsigned, "schema_version": "1.0.0", "lock_digest": digest, "issues": []}
    migrated = CompileResult.from_lock_payload(payload)
    assert migrated.recommendation is None
    assert {i.code for i in migrated.issues} == {"deadline_exceeded"}
    assert not any(n.reusable for c in migrated.candidates for n in c.dag.nodes)
    assert CompileResult.from_lock_payload(migrated.lock_payload()) == migrated
    with pytest.raises(ValueError, match="digest mismatch"):
        CompileResult.from_lock_payload({**payload, "recommendation": "balanced"})


def test_blank_goal_and_infinite_budget_rejected() -> None:
    compiler = WorkflowCompiler(ROOT)
    with pytest.raises(ValueError, match="blank"):
        compiler.compile("  ")
    with pytest.raises(ValueError, match="finite"):
        compiler.compile("feature", budget=float("inf"))
    with pytest.raises(ValueError, match="GoalIR"):
        compiler.compile(GoalIR(goal="feature", deliverables=["x"]), token_budget=1)


def test_type_checker_detects_schema_mismatch() -> None:
    registry = SkillRegistry(ROOT)
    producer = _capsule("test.producer", ["data.value"], schemas={"data.value": "data/v1"})
    consumer = _capsule(
        "test.consumer",
        ["result.value"],
        ["data.value"],
        schemas={"data.value": "data/v2", "result.value": "result/v1"},
    )
    registry.register(producer)
    registry.register(consumer)
    dag = WorkflowDAG(nodes=[_node(producer), _node(consumer, [producer.id])])
    goal = GoalIR(goal="test", deliverables=["result.value"])

    issues = WorkflowTypeChecker(registry).validate(goal, dag)
    assert "schema_mismatch" in {issue.code for issue in issues}


def test_type_checker_detects_parallel_resource_conflict() -> None:
    registry = SkillRegistry(ROOT)
    left = _capsule("test.left", ["left.out"], writes=["src/shared.py"])
    right = _capsule("test.right", ["right.out"], writes=["src/shared.py"])
    registry.register(left)
    registry.register(right)
    dag = WorkflowDAG(nodes=[_node(left), _node(right)])
    goal = GoalIR(goal="test", deliverables=["left.out", "right.out"])

    issues = WorkflowTypeChecker(registry).validate(goal, dag)
    assert "resource_conflict" in {issue.code for issue in issues}


def test_an_unrelated_earlier_layer_cannot_satisfy_a_dependency() -> None:
    registry = SkillRegistry(ROOT)
    producer = _capsule("test.producer", ["data.value"])
    other = _capsule("test.other", ["unrelated"])
    consumer = _capsule("test.consumer", ["result"], ["data.value"])
    for capsule in (producer, other, consumer):
        registry.register(capsule)
    dag = WorkflowDAG(nodes=[_node(producer), _node(other), _node(consumer, [other.id])])
    issues = WorkflowTypeChecker(registry).validate(
        GoalIR(goal="test", deliverables=["result"]), dag
    )
    assert [(i.code, i.node_id, i.capability) for i in issues] == [
        ("capability_gap", consumer.id, "data.value")
    ]


def test_type_checker_detects_cycle() -> None:
    registry = SkillRegistry(ROOT)
    left = _capsule("test.left", ["left.out"])
    right = _capsule("test.right", ["right.out"])
    registry.register(left)
    registry.register(right)
    dag = WorkflowDAG(nodes=[_node(left, [right.id]), _node(right, [left.id])])
    goal = GoalIR(goal="test", deliverables=["left.out"])

    issues = WorkflowTypeChecker(registry).validate(goal, dag)
    assert [issue.code for issue in issues] == ["cycle"]
