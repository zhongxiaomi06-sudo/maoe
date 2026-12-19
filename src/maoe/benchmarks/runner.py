"""Execute controlled, repeatable comparisons through the public MAOE engine."""

from __future__ import annotations

import hashlib
import json
import math
import platform
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from itertools import product
from pathlib import Path
from time import perf_counter_ns

import click

from maoe.benchmarks.fixture import CASES, DELAY_MS, MICROCREDITS, PARENTS, LedgerClient
from maoe.config import RunConfig
from maoe.models.routing import DEFAULT_MODELS
from maoe.orchestrator import MAOEEngine
from maoe.runtime.journal import digest

STRATEGIES = ("serial", "ready", "critical")
PROFILES = {
    "default": {},
    "fast_only": {"force_tier": "fast", "max_attempts": 1, "enable_escalation": False},
    "balanced_only": {"force_tier": "balanced", "enable_escalation": False},
    "aggressive_escalation": {"force_tier": "fast", "max_attempts": 5},
    "conservative": {"enable_quality_gate": False, "enable_escalation": False, "max_attempts": 1},
}


def configuration(profile: str, strategy: str) -> RunConfig:
    return RunConfig(
        strategy=strategy,
        max_concurrent=1 if strategy == "serial" else 2,
        quality_model=DEFAULT_MODELS[0].name,
        **PROFILES[profile],
    )


def _version() -> str:
    try:
        return version("maoe")
    except PackageNotFoundError:
        return "uninstalled"


def _source_digest() -> str:
    root = Path(__file__).resolve().parents[1]
    files = {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*.py"))
    }
    return digest(json.dumps(files, sort_keys=True))


async def run_trial(task: str, profile: str, strategy: str, repeat: int) -> dict:
    case = CASES[task]
    config = configuration(profile, strategy)
    client = LedgerClient(case.faulty_attempts)
    engine = MAOEEngine(config=config, client=client)
    try:
        start = perf_counter_ns()
        result = await engine.run(case.goal)
        elapsed_ns = perf_counter_ns() - start
    finally:
        await engine.close()

    data = result.model_dump(mode="json")
    nodes = data["subtask_results"]
    output = data["output"]
    calls = [e for e in data["events"] if e["type"] == "call_finished"]
    reviews = [e for e in data["events"] if e["type"] == "quality"]
    # Cross-check settlement against the recorded calls, including failed attempts.
    reconciled = (
        data["usage_known"]
        and 0 < len(calls) == data["calls"]
        and all(
            e.get(k) is not None for e in calls for k in ("input_tokens", "output_tokens", "cost")
        )
        and sum(e["input_tokens"] + e["output_tokens"] for e in calls) == data["total_tokens"]
        and data["total_cost"] is not None
        and math.isclose(sum(e["cost"] for e in calls), data["total_cost"], abs_tol=1e-9)
    )
    completed = data["status"] == "completed"
    full_graph = (
        len(nodes) == len(PARENTS)
        and {n["id"]: n["dependencies"] for n in nodes} == PARENTS
        and all(n["status"] == "completed" for n in nodes)
    )
    rejection = None
    if not completed:
        rejection = "execution"
    elif not full_graph:
        rejection = "graph"
    elif not case.matches(output):
        rejection = "answer"
    return {
        "task": task,
        "profile": profile,
        "strategy": strategy,
        "repeat": repeat,
        "input_sha256": digest(case.goal),
        "output_sha256": digest(output) if output else None,
        "elapsed_ns": elapsed_ns,
        "completed": completed,
        "accepted": rejection is None,
        "rejection": rejection,
        "review_calls": len(reviews),
        "review_failures": sum(not v["passed"] for v in reviews),
        "retries": sum(max(0, n["attempts"] - 1) for n in nodes),
        "escalations": sum(n["escalation_count"] for n in nodes),
        "calls_by_label": dict(Counter(e["model"] for e in calls)),
        "synthetic_tokens": data["total_tokens"] if reconciled else None,
        "simulated_credits": data["total_cost"] if reconciled else None,
        "usage_reconciled": reconciled,
        "engine": data,
    }


def summarize(rows: list[dict]) -> dict:
    """Every trial is in the denominator, including failures and retries' costs."""
    times = [r["elapsed_ns"] / 1e6 for r in rows]
    metered = all(r["usage_reconciled"] for r in rows)
    return {
        "profile": rows[0]["profile"],
        "strategy": rows[0]["strategy"],
        "trials": len(rows),
        "completed": sum(r["completed"] for r in rows),
        "accepted": sum(r["accepted"] for r in rows),
        "rejections": dict(Counter(r["rejection"] for r in rows if r["rejection"])),
        "review_calls": sum(r["review_calls"] for r in rows),
        "review_failures": sum(r["review_failures"] for r in rows),
        "retries": sum(r["retries"] for r in rows),
        "escalations": sum(r["escalations"] for r in rows),
        "mean_ms": statistics.mean(times),
        "median_ms": statistics.median(times),
        "synthetic_tokens": sum(r["synthetic_tokens"] for r in rows) if metered else None,
        "simulated_credits": round(sum(r["simulated_credits"] for r in rows), 9)
        if metered
        else None,
        "usage_reconciled": metered,
    }


async def run_suite(
    destination: Path,
    profiles: list[str],
    strategies: list[str],
    tasks: list[str],
    repeat: int,
    verbose: bool,
) -> dict:
    """Run one trial at a time. Reverse each even round to vary order effects."""
    pairs = list(product(profiles, strategies))
    trials = list(product(tasks, pairs))
    groups = defaultdict(list)
    started = datetime.now(UTC)
    hasher = hashlib.sha256()
    with (destination / "runs.jsonl").open("xb") as stream:
        for iteration in range(1, repeat + 1):
            for task, pair in trials if iteration % 2 else reversed(trials):
                profile, strategy = pair
                if verbose:
                    click.echo(f"{iteration}/{repeat} {task} {profile} {strategy}", err=True)
                row = await run_trial(task, profile, strategy, iteration)
                line = (json.dumps(row, allow_nan=False, sort_keys=True) + "\n").encode()
                stream.write(line)
                stream.flush()
                hasher.update(line)
                # The full event stream stays on disk. Retain compact counters for grouping.
                groups[pair].append({k: v for k, v in row.items() if k != "engine"})
    return {
        "schema": "maoe-ledger-v1",
        "started_utc": started.isoformat(),
        "maoe": _version(),
        "source_sha256": _source_digest(),
        "python": platform.python_version(),
        "pydantic": version("pydantic"),
        "system": platform.system(),
        "machine": platform.machine(),
        "repeat": repeat,
        "cases": {task: asdict(CASES[task]) for task in tasks},
        "dependencies": PARENTS,
        "configurations": [
            {"profile": p, **configuration(p, s).model_dump(mode="json")} for p, s in pairs
        ],
        "measurement": {
            "backend": "deterministic in-process double, no model inference or billing",
            "clock": "perf_counter_ns around engine.run, includes synthetic async waits",
            "execution_wait_ms": DELAY_MS,
            "execution_slots": "1 serial, 2 ready or critical",
            "order": "task, profile, strategy. Reverse order on even rounds",
            "tokens": "ceil(UTF-8 bytes/4) on sorted JSON [messages, response_format] and on reply",
            "microcredits_per_input_token": MICROCREDITS,
            "output_price_multiplier": 2,
            "fault": "First faulty_attempts sales replies omit one cent and mark incomplete",
            "oracle": "Require completed DAG and exact integer object equality to expected",
        },
        "runs_sha256": hasher.hexdigest(),
        "summary": [summarize(groups[pair]) for pair in pairs],
    }
