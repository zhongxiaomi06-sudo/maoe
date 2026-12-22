# AGENTS

## Mandatory project admission

Every registered project needs its own local Git repository and a separate, verified GitHub origin. Use the owner controller for registration, reactivation and execution. Initialize missing Git metadata only at the designated root. Create a private empty GitHub repository when no remote exists. Verify the owner, repository ID, visibility, write permission and live remote before starting work. Stop on conflicting ownership, duplicate bindings or unreachable remotes. Keep history and cancellation available.

Do not stage or commit business files, push, change visibility, publish or merge on the strength of registration. Keep credentials, project mappings, feedback bodies and artifacts outside this repository. Run engine regressions with disposable fixtures and simulated cloud interfaces. See [engineering policy](docs/engineering-loop.md).

## Planner

Break a goal into executable nodes, dependencies, and acceptance criteria.

## Architect

Set module boundaries, data contracts, and escalation points.

## Code Agent

Implement approved nodes only.

## Test Agent

Add and run tests, report failures with evidence.

## Review Agent

Check correctness, contract coverage, and regressions.

## Debug Agent

Trace failing evidence back to the smallest plausible root cause.

## Research Agent

Read authoritative source material before changing behavior.

## Loop Operator

Stop runaway execution, detect stagnation, and request intervention.
