import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from maoe.benchmarks.local import CASES, grade
from maoe.llm import LLMResponse
from maoe.main import cli
from maoe.orchestrator import EngineResult, agent_orchestrator


class LocalDouble:
    """Use the actual CLI and budget with a deterministic fixed task."""

    def __init__(self, port):
        self.port = port

    async def chat(self, messages, model, **kwargs):
        prompt, raw = messages[-1]["content"].split("\nInput JSON:\n")
        data = json.loads(raw)
        if prompt.startswith("Break"):
            tasks = [
                {"id": "a", "description": "线上", "dependencies": []},
                {"id": "b", "description": "门店", "dependencies": []},
                {"id": "c", "description": "汇总", "dependencies": ["a", "b"]},
            ]
            if data["description"] == "cycle":
                tasks[0]["dependencies"] = ["c"]
            body = json.dumps({"subtasks": tasks})
        elif prompt.startswith("Analyze"):
            body = '{"level":2,"score":0.4}'
        elif prompt.startswith("Execute"):
            body = {"线上": "1000 分", "门店": "910 分", "汇总": "\n".join(CASES["asymmetric"][1])}[
                data["description"]
            ]
        else:
            body = '{"pass":true,"score":0.85}'
        return LLMResponse(body, model, 1, 1)

    async def close(self):
        pass


@pytest.mark.parametrize("as_json", [True, False])
def test_cli_model_success_and_graph_error(tmp_path, monkeypatch, as_json):
    monkeypatch.setattr(agent_orchestrator, "LLMClient", LocalDouble)
    flags = ["--model", "mock", "--runs-dir", str(tmp_path)] + (["--json"] if as_json else [])
    runner = CliRunner()
    valid = runner.invoke(cli, ["run", "combine", *flags])
    assert valid.exit_code == 0
    assert "总计 1910 分" in valid.stdout
    broken = runner.invoke(cli, ["run", "cycle", *flags])
    assert broken.exit_code == 1
    assert "dependency_cycle" in broken.output
    if as_json:
        result = json.loads(broken.stdout)
        assert result["subtask_results"] == [] and result["total_tokens"] == 2
        assert json.loads(valid.stdout)["output"] == "\n".join(CASES["asymmetric"][1])


def test_local_oracle_checks_artifacts_and_branches(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_orchestrator, "LLMClient", LocalDouble)
    run = CliRunner().invoke(
        cli,
        ["benchmark-local", "--model", "mock", "--runs-dir", str(tmp_path), "--case", "asymmetric"],
    )
    assert run.exit_code == 0, run.output
    trial = json.loads(Path(json.loads(run.output)["trial"]).read_bytes())
    assert trial["oracle"]["accepted"]
    result = EngineResult.model_validate(trial["engine"])
    result.subtask_results[0].output = "910 分"
    assert not grade(result, "asymmetric")["accepted"]
    result = EngineResult.model_validate(trial["engine"])
    path = Path(result.artifact)
    path.write_bytes(b"\xff")
    assert not grade(result, "asymmetric")["answer"]
    path.unlink()
    assert not grade(result, "asymmetric")["answer"]
