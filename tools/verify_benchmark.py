"""Reconcile a maoe-ledger-v1 report and its JSONL evidence, without running MAOE.

This checks consistency, not provenance. The digest is stored alongside the data.
"""

import argparse
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

# Frozen v1 contract, independent of the implementation being measured.
PROFILES = {
    # initial tier, attempt limit, escalation, quality gate
    "default": (None, 3, True, True),
    "fast_only": ("fast", 1, False, True),
    "balanced_only": ("balanced", 3, False, True),
    "aggressive_escalation": ("fast", 5, True, True),
    "conservative": (None, 1, False, False),
}
SLOTS = {"serial": 1, "ready": 2, "critical": 2}
RATES = {"gpt-4o-mini": 1, "gpt-4o": 2, "gpt-5": 4, "gpt-5.5": 8}
DAG = {
    "sales": [],
    "refunds": [],
    "collections": [],
    "net": ["sales", "refunds"],
    "balance": ["net", "collections"],
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def fields(data, **expected):
    for key, value in expected.items():
        actual = data[key]
        same = (
            math.isclose(actual, value, rel_tol=0, abs_tol=1e-12)
            if type(value) is float
            else actual == value
        )
        check(type(actual) is type(value) and same, f"inconsistent {key}")


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def verify_trial(row, config, case):
    engine = row["engine"]
    fields(config, **engine["config"], profile=row["profile"])
    check(len(config) == len(engine["config"]) + 1, "missing configuration field")
    entries = case["entries"]
    goal = "Reconcile ledger in cents.\n" + json.dumps(entries, sort_keys=True)
    fields(
        engine,
        description=goal,
        mode="injected",
        external_tools_executed=False,
        cost_basis="injected_units",
        usage_known=True,
    )
    check(type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0, "invalid duration")
    net = sum(entries["sales"]) - sum(entries["refunds"])
    paid = sum(entries["collections"])
    expected = {"net": net, "collections": paid, "balance": net - paid}
    fields(case, expected=expected, faulty_attempts={"ledger": 0, "ledger-retry": 2}[row["task"]])
    nodes = engine["subtask_results"]
    check(len(nodes) == len(DAG) and {n["id"]: n["dependencies"] for n in nodes} == DAG, "bad DAG")
    for node in nodes:
        fields(node, output_sha256=sha(node["output"]) if node["output"] else None)
    completed = all(n["status"] == "completed" for n in nodes)
    output = engine["output"]
    leaf = next(n for n in nodes if n["id"] == "balance")
    fields(
        engine,
        status="completed" if completed else "failed",
        output=leaf["output"] if completed else "",
    )
    answer = json.loads(output, object_pairs_hook=unique) if completed else {}
    accepted = answer == expected and all(type(n) is int for n in answer.values())
    fields(
        row,
        input_sha256=sha(goal),
        output_sha256=sha(output) if output else None,
        completed=completed,
        accepted=accepted,
        rejection=None if accepted else ("answer" if completed else "execution"),
    )

    calls = [e for e in engine["events"] if e["type"] == "call_finished"]
    check(
        calls and sorted(e["call_id"] for e in calls) == list(range(1, len(calls) + 1)), "call IDs"
    )
    tokens = 0
    for call in calls:
        i, o = call["input_tokens"], call["output_tokens"]
        check(type(i) is type(o) is int and min(i, o) >= 0, "invalid token usage")
        tokens += i + o
        fields(call, cost=RATES[call["model"]] * (i + 2 * o) / 1e6)
    cost = sum(c["cost"] for c in calls)
    fields(engine, calls=len(calls), total_tokens=tokens, total_cost=cost)
    executed = Counter(c["node_id"] for c in calls if c["stage"] == "execute")
    check(executed == Counter({n["id"]: n["attempts"] for n in nodes}), "attempt counts")
    reviews = [e for e in engine["events"] if e["type"] == "quality"]
    expected_reviews = executed if config["enable_quality_gate"] else Counter()
    check(Counter(e["node_id"] for e in reviews) == expected_reviews, "quality gate coverage")
    fields(
        row,
        usage_reconciled=True,
        synthetic_tokens=tokens,
        simulated_credits=cost,
        calls_by_label=dict(Counter(c["model"] for c in calls)),
        review_calls=len(reviews),
        review_failures=sum(not e["passed"] for e in reviews),
        retries=sum(max(0, n["attempts"] - 1) for n in nodes),
        escalations=sum(n["escalation_count"] for n in nodes),
    )


def verify(path):
    report = json.loads((path / "report.json").read_bytes(), object_pairs_hook=unique)
    fields(report, schema="maoe-ledger-v1", dependencies=DAG)
    fields(report["measurement"], microcredits_per_input_token=RATES, output_price_multiplier=2)
    configs = {}
    for cfg in report["configurations"]:
        p, s = cfg["profile"], cfg["strategy"]
        tier, limit, escalate, gate = PROFILES[p]
        fields(
            cfg,
            max_concurrent=SLOTS[s],
            force_tier=tier,
            max_attempts=limit,
            enable_escalation=escalate,
            enable_quality_gate=gate,
            quality_model="gpt-4o-mini",
        )
        check((p, s) not in configs, "duplicate configuration")
        configs[p, s] = cfg
    profiles = {p for p, _ in configs}
    strategies = {s for _, s in configs}
    check(configs and set(configs) == set(product(profiles, strategies)), "incomplete matrix")
    repeat = report["repeat"]
    check(type(repeat) is int and 1 <= repeat <= 100 and report["cases"], "empty or invalid suite")
    missing = set(product(configs, report["cases"], range(1, repeat + 1)))
    groups, ids, digest = defaultdict(list), set(), hashlib.sha256()
    with (path / "runs.jsonl").open("rb") as stream:
        for number, line in enumerate(stream, 1):
            digest.update(line)
            row = json.loads(line, object_pairs_hook=unique)
            pair = row["profile"], row["strategy"]
            key = pair, row["task"], row["repeat"]
            run_id = row["engine"]["task_id"]
            check(
                type(row["repeat"]) is int and key in missing and run_id not in ids,
                f"duplicate or unexpected trial on line {number}",
            )
            missing.remove(key)
            ids.add(run_id)
            verify_trial(row, configs[pair], report["cases"][row["task"]])
            del row["engine"]
            groups[pair].append(row)
    fields(report, runs_sha256=digest.hexdigest())
    check(not missing, f"missing {len(missing)} trials")
    totals = (
        "completed",
        "accepted",
        "review_calls",
        "review_failures",
        "retries",
        "escalations",
        "synthetic_tokens",
    )
    for summary in report["summary"]:
        rows = groups.pop((summary["profile"], summary["strategy"]))
        times = [r["elapsed_ns"] / 1e6 for r in rows]
        fields(
            summary,
            trials=len(rows),
            mean_ms=statistics.mean(times),
            median_ms=statistics.median(times),
            usage_reconciled=True,
            rejections=dict(Counter(r["rejection"] for r in rows if r["rejection"])),
            simulated_credits=round(sum(r["simulated_credits"] for r in rows), 9),
            **{k: sum(r[k] for r in rows) for k in totals},
        )
    check(not groups, "missing summary")
    accepted = sum(s["accepted"] for s in report["summary"])
    return f"Verified {len(ids)} trials across {len(configs)} configurations ({accepted} accepted)"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        print(verify(args.directory))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
