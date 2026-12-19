"""All tests use the in-process fixture. No generated program is executed."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from maoe.benchmarks import benchmark
from maoe.benchmarks.fixture import CASES, MICROCREDITS
from maoe.benchmarks.runner import STRATEGIES, run_trial, summarize


@pytest.mark.parametrize(
    "output",
    [
        '{"net":5600,"collections":5500,"balance":101}',
        '{"net":5600,"collections":5500,"balance":100.0}',
        '{"net":5600,"collections":5500,"balance":0,"balance":100}',
        '{"net":5600,"collections":5500,"balance":100,"extra":true}',
        '["net","collections","balance"]',
        "Not JSON",
    ],
)
def test_oracle_rejects_markers_wrong_types_and_duplicate_keys(output: str) -> None:
    assert not CASES["ledger"].matches(output)


@pytest.mark.parametrize(
    ("profile", "completed", "accepted", "reviews", "retries", "upgrades", "leaf_tier"),
    [
        ("default", True, True, 7, 2, 2, "powerful"),
        ("fast_only", False, False, 3, 0, 0, None),
        ("balanced_only", True, True, 7, 2, 0, "balanced"),
        ("aggressive_escalation", True, True, 7, 2, 2, "fast"),
        ("conservative", True, False, 0, 0, 0, "powerful"),
    ],
)
async def test_fault_profile_behaviour_and_accounting(
    profile, completed, accepted, reviews, retries, upgrades, leaf_tier
) -> None:
    row = await run_trial("ledger-retry", profile, "ready", 1)
    assert row["completed"] is completed
    assert row["accepted"] is accepted
    assert row["review_calls"] == reviews
    assert row["retries"] == retries
    assert row["escalations"] == upgrades
    assert row["usage_reconciled"] and row["elapsed_ns"] > 0

    engine = row["engine"]
    assert engine["mode"] == "injected" and not engine["external_tools_executed"]
    nodes = {n["id"]: n for n in engine["subtask_results"]}
    calls = [e for e in engine["events"] if e["type"] == "call_finished"]
    credits = sum(
        MICROCREDITS[e["model"]] * (e["input_tokens"] + 2 * e["output_tokens"]) for e in calls
    )
    assert row["simulated_credits"] == pytest.approx(credits / 1_000_000)
    assert row["synthetic_tokens"] == sum(e["input_tokens"] + e["output_tokens"] for e in calls)
    if not completed:
        assert row["rejection"] == "execution"
        assert nodes["sales"]["status"] == "failed"
        assert nodes["collections"]["status"] == "completed"
        assert nodes["balance"]["status"] == nodes["net"]["status"] == "blocked"
        assert nodes["net"]["attempts"] == nodes["balance"]["attempts"] == 0
    else:
        assert nodes["balance"]["tier"] == leaf_tier
        if accepted:
            assert row["review_failures"] == 2
            assert nodes["sales"]["quality_score"] == 0.7
            assert json.loads(engine["output"]) == CASES["ledger-retry"].expected
        else:
            assert row["rejection"] == "answer"
            assert nodes["sales"]["quality_passed"] is None
            assert json.loads(engine["output"])["balance"] == -51


def test_repeated_cli_rows_and_summary_are_reconcilable(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(
        benchmark,
        ["--strategy", "all", "-t", "ledger", "-o", str(tmp_path), "--repeat", "2", "--json"],
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    directory = Path(report.pop("directory"))
    assert report == json.loads((directory / "report.json").read_text())
    assert "替身" in (directory / "report.md").read_text()
    raw = (directory / "runs.jsonl").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == report["runs_sha256"]
    trials = [json.loads(line) for line in raw.splitlines()]
    assert len(trials) == len(STRATEGIES) * 2
    assert all(t["accepted"] for t in trials)
    assert len({t["output_sha256"] for t in trials}) == 1
    for trial in trials:
        events = trial["engine"]["events"]
        starts = [e["node_id"] for e in events if e["type"] == "node_started"]
        if trial["strategy"] == "critical":
            assert starts[:2] == ["sales", "refunds"]
        else:
            assert starts[0] == "collections"
        cfg = trial["engine"]["config"]
        assert {"profile": trial["profile"], **cfg} in report["configurations"]
    assert {c["strategy"] for c in report["configurations"]} == set(STRATEGIES)
    assert len(report["summary"]) == len(STRATEGIES)
    for summary in report["summary"]:
        rows = [r for r in trials if r["strategy"] == summary["strategy"]]
        assert [r["repeat"] for r in rows] == [1, 2]
        assert summary == summarize(rows)
        assert summary["accepted"] == summary["completed"] == 2


def test_cli_rejects_ungraded_prompts_and_invalid_repetition(tmp_path: Path) -> None:
    for flags in (["--task", "code-fibonacci"], ["--repeat", "0"]):
        result = CliRunner().invoke(benchmark, ["-o", str(tmp_path), *flags])
        assert result.exit_code == 2
    assert not list(tmp_path.iterdir())


async def test_mixed_outcomes_retain_denominator_and_unknown_charges(monkeypatch) -> None:
    good = await run_trial("ledger", "fast_only", "serial", 1)
    bad = await run_trial("ledger-retry", "fast_only", "serial", 1)
    totals = summarize([good, bad])
    assert totals["accepted"] == 1 and totals["trials"] == 2
    assert totals["rejections"] == {"execution": 1}
    assert totals["synthetic_tokens"] == good["synthetic_tokens"] + bad["synthetic_tokens"]
    assert totals["simulated_credits"] == pytest.approx(
        good["simulated_credits"] + bad["simulated_credits"]
    )

    from maoe.benchmarks.fixture import LedgerClient

    original = LedgerClient.chat

    async def omit_usage(self, **kwargs):
        reply = await original(self, **kwargs)
        reply.usage_input_tokens = None
        return reply

    monkeypatch.setattr(LedgerClient, "chat", omit_usage)
    incomplete = await run_trial("ledger", "fast_only", "serial", 2)
    assert not incomplete["usage_reconciled"] and not incomplete["accepted"]
    totals = summarize([good, incomplete])
    assert totals["synthetic_tokens"] is None and totals["simulated_credits"] is None
