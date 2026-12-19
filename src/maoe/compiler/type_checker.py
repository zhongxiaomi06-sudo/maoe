from __future__ import annotations

from decimal import Decimal

from maoe.models.capsule import RiskLevel, SkillCapsule
from maoe.models.workflow import CompileIssue, GoalIR, WorkflowDAG, WorkflowEstimate
from maoe.registry import SkillRegistry


class StaticValidationError(ValueError):
    def __init__(self, issues: list[CompileIssue]) -> None:
        self.issues = issues
        super().__init__("; ".join(issue.message for issue in issues))


class WorkflowTypeChecker:
    def __init__(self, registry: SkillRegistry) -> None:
        self._registry = registry

    def validate(self, goal: GoalIR, dag: WorkflowDAG) -> list[CompileIssue]:
        issues = self.validate_structure(goal, dag)
        return issues or self.estimate(dag).violations(goal)

    def estimate(self, dag: WorkflowDAG) -> WorkflowEstimate:
        """Layer barriers and capsule declarations are assumptions, not execution data."""
        lookup = dag.node_map()
        capsules = [self._registry.get(n.skill_id, n.skill_version) for n in dag.nodes]
        # Compare the declared decimal values without rounding small overruns away.
        cost = sum(Decimal(str(n.expected_cost)) for n in dag.nodes)
        latency = sum(
            Decimal(str(max(lookup[node_id].expected_seconds for node_id in layer)))
            for layer in dag.layers()
        )
        return WorkflowEstimate(
            estimated_cost=float(cost),
            estimated_tokens=sum(n.expected_tokens for n in dag.nodes),
            estimated_seconds=float(latency),
            predicted_quality=min((c.quality.minimum_score for c in capsules), default=0.0),
            predicted_reliability=min((c.historical_success for c in capsules), default=0.0),
            risk=max((c.risk.level for c in capsules), default=RiskLevel.LOW),
        )

    def validate_structure(self, goal: GoalIR, dag: WorkflowDAG) -> list[CompileIssue]:
        issues: list[CompileIssue] = []
        lookup = dag.node_map()

        if len(lookup) != len(dag.nodes):
            issues.append(CompileIssue(code="duplicate_node", message="duplicate workflow node"))
        for node in dag.nodes:
            if len(set(node.dependencies)) != len(node.dependencies):
                issues.append(
                    CompileIssue(
                        code="duplicate_dependency",
                        message=f"{node.id} has duplicate dependencies",
                        node_id=node.id,
                    )
                )
            unknown = sorted(set(node.dependencies) - set(lookup))
            for dependency in unknown:
                issues.append(
                    CompileIssue(
                        code="unknown_dependency",
                        message=f"{node.id} depends on unknown node {dependency}",
                        node_id=node.id,
                    )
                )

        if issues:
            return issues

        try:
            layers = dag.layers()
        except ValueError:
            return [
                CompileIssue(
                    code="cycle",
                    message="workflow dependency graph contains a cycle",
                )
            ]

        environment = set(goal.environment_capabilities)
        capsules: dict[str, SkillCapsule] = {}
        for node in dag.nodes:
            capsules[node.id] = self._registry.get(node.skill_id, node.skill_version)

        for layer in layers:
            for node_id in layer:
                node = lookup[node_id]
                capsule = capsules[node_id]
                # A producer in an earlier layer may be on an unrelated branch.
                schemas = {
                    capability: capsules[dep].capabilities.schemas.get(capability)
                    for dep in node.dependencies
                    for capability in lookup[dep].provides
                }
                missing = sorted(set(node.requires) - environment - schemas.keys())
                for capability in missing:
                    issues.append(
                        CompileIssue(
                            code="capability_gap",
                            message=f"{node.id} requires unavailable capability {capability}",
                            node_id=node.id,
                            capability=capability,
                        )
                    )
                for capability in node.requires:
                    expected = capsule.capabilities.schemas.get(capability)
                    actual = schemas.get(capability)
                    if expected and actual and expected != actual:
                        issues.append(
                            CompileIssue(
                                code="schema_mismatch",
                                message=(
                                    f"{node.id} expects {capability} schema {expected}, "
                                    f"but upstream provides {actual}"
                                ),
                                node_id=node.id,
                                capability=capability,
                            )
                        )
            issues.extend(self._resource_conflicts(layer, lookup))

        for deliverable in goal.deliverables:
            producers = [node for node in dag.nodes if deliverable in node.provides]
            if deliverable not in environment and not producers:
                issues.append(
                    CompileIssue(
                        code="missing_deliverable",
                        message=f"workflow does not produce required deliverable {deliverable}",
                        capability=deliverable,
                    )
                )
                continue
            if producers and not any(node.validators for node in producers):
                issues.append(
                    CompileIssue(
                        code="missing_validator",
                        message=f"deliverable {deliverable} has no validator",
                        capability=deliverable,
                    )
                )

        for node in dag.nodes:
            capsule = capsules[node.id]
            if capsule.effects.network == "write" and not goal.constraints.network_write:
                issues.append(
                    CompileIssue(
                        code="permission_conflict",
                        message=f"{node.id} requires network write permission",
                        node_id=node.id,
                    )
                )
            if capsule.effects.filesystem == "write" and "filesystem.write" not in environment:
                issues.append(
                    CompileIssue(
                        code="permission_conflict",
                        message=f"{node.id} requires filesystem.write",
                        node_id=node.id,
                    )
                )
        return issues

    @staticmethod
    def _resource_conflicts(layer: list[str], lookup: dict) -> list[CompileIssue]:
        issues: list[CompileIssue] = []
        for index, left_id in enumerate(layer):
            left = lookup[left_id]
            for right_id in layer[index + 1 :]:
                right = lookup[right_id]
                left_writes = set(left.writes)
                right_writes = set(right.writes)
                overlap = left_writes & right_writes
                wildcard = ("*" in left_writes and bool(right_writes)) or (
                    "*" in right_writes and bool(left_writes)
                )
                if overlap or wildcard:
                    resources = sorted(overlap) or ["*"]
                    issues.append(
                        CompileIssue(
                            code="resource_conflict",
                            message=(
                                f"parallel nodes {left_id} and {right_id} write shared resources "
                                f"{resources}"
                            ),
                        )
                    )
        return issues
