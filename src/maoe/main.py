"""Local-only command line interface."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import click
from pydantic import ValidationError

from maoe.benchmarks import benchmark
from maoe.benchmarks.local import benchmark_local
from maoe.bootstrap import BootstrapLoader
from maoe.compiler import WorkflowCompiler
from maoe.config import RunConfig
from maoe.orchestrator import EngineResult, MAOEEngine
from maoe.runtime.journal import Journal


@click.group()
@click.version_option(package_name="maoe")
def cli() -> None:
    """MAOE · Offline computation, optional local text inference and static prediction."""


def _fail(code: str, as_json: bool):
    if as_json:
        click.echo(json.dumps({"status": "failed", "error": code, "subtask_results": []}))
    else:
        click.echo(f"Failed · {code}", err=True)
    raise click.exceptions.Exit(1)


def _print(result: EngineResult, as_json: bool, verbose: bool):
    if verbose:
        for event in result.events:
            click.echo(json.dumps(event, ensure_ascii=False), err=True)
    if as_json:
        click.echo(result.model_dump_json(indent=2))
    else:
        click.echo(f"{result.task_id} · {result.mode} · {result.status}")
        for node in result.subtask_results:
            reason = f" ({node.error})" if node.error else ""
            click.echo(f"  {node.id} [{node.role}] {node.status.value}{reason}")
        usage = "" if result.usage_known else " (incomplete usage)"
        click.echo(f"{result.calls} calls · {result.total_tokens} tokens{usage}")
        if result.output:
            click.echo("\n" + result.output)
        if result.artifact:
            click.echo(f"\nSaved to {result.artifact}")
        if result.error:
            click.echo(result.error, err=True)
    if result.status == "failed":
        raise click.exceptions.Exit(1)


def _launch(engine: MAOEEngine, coroutine, as_json: bool, verbose: bool):
    async def execute():
        try:
            return await coroutine
        finally:
            await engine.close()

    try:
        result = asyncio.run(execute())
    except (ValueError, OSError) as exc:
        _fail(_safe_error(exc), as_json)
    _print(result, as_json, verbose)


def _safe_error(exc: Exception) -> str:
    codes = {
        "run_busy",
        "invalid_run_id",
        "checkpoint_mismatch",
        "delivery_mismatch",
        "artifact_mismatch",
        "unresolved_call_or_plan",
        "interrupted_model_node",
        "injected_client_not_replayable",
    }
    if str(exc) in codes:
        return str(exc)
    return "storage_error" if isinstance(exc, OSError) else "invalid_checkpoint"


def result_options(func):
    func = click.option(
        "--runs-dir",
        type=click.Path(path_type=Path, file_okay=False),
        default=".maoe/runs",
        show_default=True,
    )(func)
    func = click.option("--json", "as_json", is_flag=True, help="Emit one JSON object.")(func)
    return click.option("-v", "--verbose", is_flag=True, help="Trace events to stderr.")(func)


@cli.command()
@click.argument("description")
@click.option("--input", "input_file", type=click.Path(path_type=Path), help="Orders JSON file.")
@click.option("--model", help="Opt in to an installed local Ollama model for a text goal.")
@click.option("--strong-model", help="Use this local model for moderate or harder work.")
@click.option("--quality-model", help="Local reviewer model. Defaults to the primary model.")
@click.option("--port", type=int, default=11434, help="Ollama on 127.0.0.1 only.")
@click.option("--strategy", type=click.Choice(["ready", "serial", "critical"]), default="ready")
@click.option("--max-concurrent", type=int, default=4)
@click.option("--max-attempts", type=int, default=3)
@click.option("--max-output-tokens", type=int, default=1024)
@click.option("--token-budget", type=int, default=32000)
@click.option("--call-budget", type=int, default=64)
@click.option("--deadline", "deadline_seconds", type=float, default=300)
@click.option("--timeout", "timeout_seconds", type=float, default=90)
@click.option("--context-bytes", type=int, default=16384)
@click.option("--stop-after", type=click.IntRange(1), help="Pause after N scheduled nodes.")
@result_options
def run(
    description: str,
    input_file: Path | None,
    runs_dir: Path,
    as_json: bool,
    verbose: bool,
    stop_after: int | None,
    **options,
):
    """Run demo, orders --input FILE, or a text goal with --model. No external tools."""
    try:
        cfg = RunConfig(**options)
    except ValidationError:
        _fail("invalid_config", as_json)
    source = ""
    if input_file is not None:
        if cfg.model or description not in ("orders", "订单对账"):
            _fail("source_requires_orders", as_json)
        try:
            if not input_file.is_file():
                _fail("invalid_input_file", as_json)
            with input_file.open("rb") as f:
                data = f.read(262_145)
            if len(data) > 262_144:
                _fail("input_too_large", as_json)
            source = data.decode()
        except (OSError, UnicodeError):
            _fail("invalid_input_file", as_json)
    engine = MAOEEngine(config=cfg, runs_dir=runs_dir)
    _launch(engine, engine.run(description, source=source, stop_after=stop_after), as_json, verbose)


@cli.command()
@click.argument("run_id")
@click.option("--stop-after", type=click.IntRange(1))
@result_options
def resume(run_id: str, runs_dir: Path, as_json: bool, verbose: bool, stop_after: int | None):
    """Validate a checkpoint and continue with the saved local model and limits."""
    engine = MAOEEngine(runs_dir=runs_dir)
    _launch(engine, engine.resume(run_id, stop_after=stop_after), as_json, verbose)


@cli.command("inspect")
@click.argument("run_id")
@result_options
def inspect_run(run_id: str, runs_dir: Path, as_json: bool, verbose: bool):
    """Read a saved run and verify its artifacts without dispatching work."""
    try:
        journal = Journal(runs_dir, run_id)
        with journal.locked(create=False):
            result = EngineResult.read(journal.load(), journal)
    except (ValueError, OSError) as exc:
        _fail(_safe_error(exc), as_json)
    _print(result, as_json, verbose)


@cli.command()
@click.option("-v", "--verbose", is_flag=True, hidden=True)
def config(verbose: bool):
    """Show defaults. No API credentials, remote endpoints or dotenv settings."""
    click.echo(RunConfig().model_dump_json(indent=2))


@cli.command()
@click.argument("goal")
@click.option("--budget", type=float, default=0.5)
@click.option("--token-budget", type=int, default=100000)
@click.option("--deadline", "deadline_seconds", type=float, default=900)
@click.option("--minimum-quality", type=float, default=0.75)
@click.option("--json", "as_json", is_flag=True)
def plan(goal: str, as_json: bool, **options):
    """Predict Python engineering workflows using bundled skill metadata. Executes no tools."""
    root = Path(__file__).resolve().parent / "_catalog"
    if not root.exists():
        root = Path(__file__).resolve().parents[2]
    try:
        BootstrapLoader(root).load()
        result = WorkflowCompiler(root).compile(goal.strip(), **options)
        payload = result.lock_payload()
    except (ValueError, OSError):
        _fail("invalid_prediction", as_json)
    if as_json:
        click.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        click.echo(f"Prediction only · {result.lock_digest}")
        for c in result.candidates:
            click.echo(
                f"{c.variant.value} · {c.estimated_tokens} tokens · "
                f"{c.estimated_seconds}s · {c.estimated_cost} estimated cost"
            )
        for issue in result.issues:
            click.echo(f"{issue.variant} · {issue.code}")
        click.echo("Recommendation · " + (result.recommendation or "infeasible"))
    if not result.feasible:
        raise click.exceptions.Exit(1)


cli.add_command(benchmark)
cli.add_command(benchmark_local)

if __name__ == "__main__":
    cli()
