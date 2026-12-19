"""Opt-in real model trial with a fixed input and an independent delivery oracle."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import click

from maoe.benchmarks.runner import _source_digest
from maoe.config import RunConfig
from maoe.orchestrator import EngineResult, MAOEEngine
from maoe.runtime.journal import digest

GOAL = (
    "请按以下三个文本子任务协作，均用中文，回答简洁。"
    "甲分析线上渠道两笔交易 +1299 分和 -299 分的净额，"
    "乙独立分析门店渠道两笔交易 +880 分和 +120 分的净额，丙依赖甲乙的结果生成对账报告。"
    "最终只写三行「线上 X 分」「门店 X 分」「总计 X 分」，将 X 换为整数。"
)
CASES = {
    "standard": (GOAL, ["线上 1000 分", "门店 1000 分", "总计 2000 分"]),
    "asymmetric": (
        GOAL.replace("+880 分和 +120 分", "+730 分和 +180 分"),
        ["线上 1000 分", "门店 910 分", "总计 1910 分"],
    ),
}


def grade(result: EngineResult, case: str) -> dict:
    """Only the synthetic trial uses this fixed oracle. Never shown to the model."""
    goal, expected = CASES[case]
    nodes = result.subtask_results
    roots = {n.id for n in nodes if not n.dependencies}
    joins = [n for n in nodes if n.dependencies]
    graph = (
        len(nodes) == 3
        and len(roots) == 2
        and len(joins) == 1
        and (set(joins[0].dependencies) == roots)
    )
    answer = False
    if result.status == "completed" and result.artifact:
        try:
            text = Path(result.artifact).read_bytes().decode()
        except (OSError, UnicodeError):
            text = ""
        answer = text == result.output and [line.strip() for line in text.splitlines()] == expected
    # A second case distinguishes channel swaps and omissions in intermediate text.
    branches = None
    if case == "asymmetric":
        branches = all(
            any(
                n.id in roots
                and label in n.description
                and re.search(rf"(?<![0-9]){amount}(?![0-9])", n.output or "")
                for n in nodes
            )
            for label, amount in (("线上", 1000), ("门店", 910))
        )
    calls = [e for e in result.events if e["type"] == "call_finished"]
    reconciled = (
        result.usage_known
        and len(calls) == result.calls
        and bool(calls)
        and sum(e["input_tokens"] + e["output_tokens"] for e in calls) == result.total_tokens
    )
    return {
        "graph": graph,
        "answer": answer,
        "usage_reconciled": reconciled,
        "accepted": graph and answer and reconciled and branches is not False,
        "branch_markers": branches,
        "expected": expected,
        "input_sha256": digest(goal),
        "output_sha256": digest(result.output) if result.output else None,
    }


async def _trial(config: RunConfig, runs_dir: Path, case: str) -> tuple[EngineResult, dict]:
    engine = MAOEEngine(config=config, runs_dir=runs_dir)
    started = datetime.now(UTC).isoformat()
    source = _source_digest()
    start = perf_counter()
    try:
        result = await engine.run(CASES[case][0])
    finally:
        await engine.close()
    elapsed = perf_counter() - start
    evidence = {
        "started_utc": started,
        "elapsed_seconds": elapsed,
        "source_sha256": source,
        "case": case,
        "oracle": grade(result, case),
        "engine": result.model_dump(mode="json"),
    }
    with (runs_dir / result.task_id / "trial.json").open("x", encoding="utf-8") as f:
        json.dump(evidence, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return result, evidence


@click.command("benchmark-local")
@click.option("--case", type=click.Choice(list(CASES)), default="standard")
@click.option("--model", required=True, help="Installed local Ollama model (no pull).")
@click.option("--port", type=click.IntRange(1, 65535), default=11434)
@click.option("--strategy", type=click.Choice(["ready", "serial", "critical"]), default="ready")
@click.option("--review/--no-review", default=True, show_default=True)
@click.option("--runs-dir", type=click.Path(path_type=Path, file_okay=False), default=".maoe/runs")
def benchmark_local(case: str, model: str, port: int, strategy: str, review: bool, runs_dir: Path):
    """Run a fixed Chinese reconciliation task on a real, local-only Ollama server."""
    try:
        config = RunConfig(
            model=model,
            port=port,
            strategy=strategy,
            enable_quality_gate=review,
            max_attempts=2,
            max_output_tokens=768,
        )
    except ValueError:
        raise click.UsageError("Invalid model configuration") from None
    result, evidence = asyncio.run(_trial(config, runs_dir, case))
    click.echo(
        json.dumps(
            {
                "trial": str(runs_dir / result.task_id / "trial.json"),
                "elapsed_seconds": evidence["elapsed_seconds"],
                "calls": result.calls,
                "tokens": result.total_tokens,
                "error": result.error,
                **evidence["oracle"],
            },
            ensure_ascii=False,
        )
    )
    if not evidence["oracle"]["accepted"]:
        raise click.exceptions.Exit(1)
