"""Exercise the independent verifier against fresh, temporary benchmark evidence."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from maoe.benchmarks import benchmark

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "verify_benchmark.py"


@pytest.fixture(scope="module")
def evidence(tmp_path_factory):
    base = tmp_path_factory.mktemp("evidence")
    result = CliRunner().invoke(
        benchmark, ["--profile", "all", "--repeat", "2", "-o", str(base), "--json"]
    )
    assert result.exit_code == 0, result.output
    return Path(json.loads(result.stdout)["directory"])


def verify(path):
    # -I -S excludes project and third-party imports. -O disables assert statements.
    return subprocess.run(
        [sys.executable, "-I", "-S", "-O", str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        cwd=path,
        timeout=10,
    )


def test_verify_real_records_including_rejected_trials(evidence):
    result = verify(evidence)
    assert result.returncode == 0, result.stderr
    assert "20 trials" in result.stdout and "16 accepted" in result.stdout


@pytest.mark.parametrize(
    "change", ["hash", "missing", "duplicate", "config", "answer", "usage", "summary"]
)
def test_reject_tampering_even_with_recomputed_digest(evidence, tmp_path, change):
    report = json.loads((evidence / "report.json").read_bytes())
    rows = [json.loads(line) for line in (evidence / "runs.jsonl").read_bytes().splitlines()]
    engine = rows[0]["engine"]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows[-1] = rows[0]
    elif change == "config":
        engine["config"]["enable_quality_gate"] = False
    elif change == "answer":
        wrong = json.dumps({"net": 5600, "collections": 5500, "balance": 101})
        leaf = next(n for n in engine["subtask_results"] if n["id"] == "balance")
        leaf["output"] = engine["output"] = wrong
        rows[0]["output_sha256"] = leaf["output_sha256"] = hashlib.sha256(
            wrong.encode()
        ).hexdigest()
    elif change == "usage":
        call = next(e for e in engine["events"] if e["type"] == "call_finished")
        call["input_tokens"] += 1
    elif change == "summary":
        report["summary"][0]["mean_ms"] += 1
    raw = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    report["runs_sha256"] = "0" * 64 if change == "hash" else hashlib.sha256(raw).hexdigest()
    (tmp_path / "runs.jsonl").write_bytes(raw)
    (tmp_path / "report.json").write_text(json.dumps(report))
    result = verify(tmp_path)
    assert result.returncode == 1 and "Verification failed" in result.stderr
