from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner

from maoe.main import cli
from maoe.models.workflow import CompileResult
from maoe.orchestrator import MAOEEngine
from maoe.runtime.journal import Journal


def invoke(runs: Path, *args, code=0):
    result = CliRunner().invoke(cli, [*args, "--runs-dir", str(runs), "--json"])
    assert result.exit_code == code, result.output
    return json.loads(result.stdout)


def test_default_is_offline(tmp_path, monkeypatch):
    def fail_if_used(*args, **kwargs):
        pytest.fail("unexpected HTTP")

    monkeypatch.setattr(httpx.AsyncClient, "send", fail_if_used)
    monkeypatch.setenv("MAOE_API_KEY", "synthetic-private-marker")
    monkeypatch.setenv("MAOE_API_BASE_URL", "https://private.invalid")
    runner = CliRunner()
    config = runner.invoke(cli, ["config"])
    assert json.loads(config.stdout)["model"] is None
    assert "private" not in config.output
    run = runner.invoke(cli, ["run", "demo", "--runs-dir", str(tmp_path), "-v"])
    assert run.exit_code == 0
    assert "| **合计** | 4 | 2000 |" in run.stdout
    assert "node_finished" in run.stderr and "online" not in run.stderr
    rejected = invoke(tmp_path, "run", "publish my private note", code=1)
    assert rejected["error"] == "use_demo_orders_or_local_model"
    assert rejected["calls"] == 0 and not rejected["external_tools_executed"]
    assert invoke(tmp_path, "inspect", rejected["task_id"], code=1)["error"] == rejected["error"]


def test_cross_process_resume_and_replay(tmp_path):
    def run(*args):
        p = subprocess.run(
            [sys.executable, "-m", "maoe", *args, "--json", "--runs-dir", "runs"],
            cwd=tmp_path,
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        )
        return json.loads(p.stdout)

    source = tmp_path / "orders.json"
    source.write_text(
        json.dumps(
            [
                {"id": "x", "channel": "杭州", "cents": 873},
                {"id": "y", "channel": "宁波", "cents": -402},
            ]
        )
    )
    before = run("run", "orders", "--input", "orders.json", "--stop-after", "2")
    assert before["status"] == "paused" and before["completed_count"] == 2
    assert before["artifact"] is None and before["output"] == ""
    source.write_text("[]")
    after = run("resume", before["task_id"])
    assert after["status"] == "completed"
    assert "| **合计** | 2 | 471 |" in after["output"]
    assert "| 宁波 | 1 | -402 |" in after["output"]
    assert (tmp_path / after["artifact"]).read_text() == after["output"]
    starts = [e["node_id"] for e in after["events"] if e["type"] == "node_started"]
    assert starts == ["validate", "total", "groups", "report"]
    assert after["events"][: len(before["events"])] == before["events"]
    assert run("resume", before["task_id"]) == after
    assert run("inspect", before["task_id"]) == after


@pytest.mark.parametrize("field", ["checkpoint", "node", "delivery"])
def test_corruption_is_not_replayed(tmp_path, field):
    run = invoke(tmp_path, "run", "demo")
    path = tmp_path / run["task_id"]
    if field == "checkpoint":
        checkpoint = path / "checkpoint.json"
        data = json.loads(checkpoint.read_bytes())
        data["payload"]["config"]["token_budget"] += 1
        checkpoint.write_text(json.dumps(data))
    elif field == "node":
        next(path.glob("node-validate-*.txt")).write_text("incorrect")
    else:
        (path / "delivery.md").write_text("incorrect")
    result = invoke(tmp_path, "resume", run["task_id"], code=1)
    assert (
        result["error"]
        == {
            "node": "artifact_mismatch",
            "delivery": "delivery_mismatch",
            "checkpoint": "checkpoint_mismatch",
        }[field]
    )


def test_reject_path_traversal_and_lock_contention(tmp_path):
    assert invoke(tmp_path, "resume", "../illegal", code=1)["error"] == "invalid_run_id"
    run = invoke(tmp_path, "run", "demo", "--stop-after", "1")
    journal = Journal(tmp_path, run["task_id"])
    with journal.locked(create=False):
        assert invoke(tmp_path, "resume", run["task_id"], code=1)["error"] == "run_busy"
    assert invoke(tmp_path, "resume", run["task_id"])["status"] == "completed"


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [{"id": "x", "channel": "A", "cents": True}],
        [{"id": "x", "channel": "A", "cents": 0.1}],
        [{"id": "x", "channel": "A", "cents": 1}] * 2,
        [{"id": "x", "channel": "A|B", "cents": 400}],
    ],
)
def test_invalid_orders_block_downstream(tmp_path, rows):
    f = tmp_path / "input.json"
    f.write_text(json.dumps(rows))
    result = invoke(tmp_path, "run", "orders", "--input", str(f), code=1)
    assert (result["failed_count"], result["blocked_count"]) == (1, 3)
    assert result["subtask_results"][-1]["blocked_by"] == ["validate"]
    assert not result["artifact"] and not result["output"]


def test_static_plan_is_prediction_and_can_be_infeasible():
    runner = CliRunner()
    goal = "实现 Python 登录功能并通过测试"
    result = runner.invoke(cli, ["plan", goal, "--json"])
    assert result.exit_code == 0
    parsed = CompileResult.from_lock_payload(json.loads(result.stdout))
    assert parsed.mode == "prediction" and parsed.feasible
    result = runner.invoke(cli, ["plan", goal, "--deadline", "1", "--json"])
    assert result.exit_code == 1
    parsed = CompileResult.from_lock_payload(json.loads(result.stdout))
    assert parsed.recommendation is None and not parsed.feasible


async def test_invalid_daemon_call_boundary_not_replayed(tmp_path):
    result = await MAOEEngine(runs_dir=tmp_path).run("demo", stop_after=1)
    journal = Journal(tmp_path, result.task_id)
    state = journal.load()
    state.backend = "ollama"
    state.config = state.config.model_copy(update={"model": "unit-test"})
    state.status = "running"
    state.nodes[1].status = type(state.nodes[1].status).RUNNING
    state.events.append({"type": "call_reserved", "node_id": state.nodes[1].id})
    journal.save(state)
    with pytest.raises(ValueError, match="interrupted_model_node"):
        await MAOEEngine(runs_dir=tmp_path).resume(result.task_id)
    state.reserved = 100
    journal.save(state)
    with pytest.raises(ValueError, match="unresolved_call_or_plan"):
        await MAOEEngine(runs_dir=tmp_path).resume(result.task_id)


def test_duplicate_order_field_does_not_silently_overwrite_amount(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text('[{"id":"a","channel":"online","cents":100,"cents":10}]')
    result = invoke(tmp_path, "run", "orders", "--input", str(f), code=1)
    assert result["failed_count"] == 1 and not result["output"]
