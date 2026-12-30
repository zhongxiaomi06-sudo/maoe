"""Recover keyboard timing solely from verified, historical physics claims."""

import re
from pathlib import Path

import helmet_thread as thread
import helmet_track as track

h = thread.h


def _load(root, key, binding, spec):
    # Only the project, linked physics digest, course and continuation kind
    # address the claim. The evidence must then match the *entire* input.
    name = thread.claim_key(dict(project=key, spec=spec))
    try:
        seal = h.regular(h.lab.private(root / "claims") / name, 64).decode("ascii")
        info, report = thread._record(root, key, seal)
    except (OSError, ValueError, KeyError, TypeError, IndexError, RecursionError) as exc:
        raise ValueError("CLOCK_HISTORY") from exc
    h.check(set(info) == {"schema", "project", "binding", "release", "bytes", "spec", "parent"}
            and type(info["schema"]) is int and info["schema"] == 1
            and type(info["release"]) is str and re.fullmatch("[a-f0-9]{40}", info["release"])
            and type(info["bytes"]) is int and 0 < info["bytes"] <= 8_000_000
            and info["binding"] == binding, "CLOCK_SOURCE")
    old = info["spec"]
    # These two temporary export directory names may change. Preserve every
    # relative filename, JSON mapping, image pin, enum, and both entry points.
    expected = dict(spec, source=old["source"],
                    modules=dict(spec["modules"], source=old["modules"]["source"]))
    h.check(h.canonical(old) == h.canonical(expected), "CLOCK_SOURCE")
    h.check(report is not None and report["executed"] is True, "CLOCK_UNRESOLVED")
    return report


def routes(store, key, binding, original):
    """Called under both controller locks after verifying the illustrated trial.

    The trial verifier checks the 22 drawing assets and recompiles the pinned
    physics for the illustrated page. Here only the old computation records
    are read. No old game, solver or release is executed.
    """
    h.check(isinstance(store, Path) and store.is_absolute()
            and type(key) is str and h.lab.ID.fullmatch(key) and key != "maoe"
            and type(binding) is str and h.HEX.fullmatch(binding)
            and type(original) is dict and type(original.get("drawing")) is dict
            and set(original) == {"source", "modules", "plans", "runner", "drawing"}, "CLOCK_INPUT")
    prior = {k: v for k, v in original.items() if k != "drawing"}
    try:
        track.validate(prior)
        spec = track.spec(prior)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ValueError("CLOCK_INPUT") from exc
    h.check(prior["runner"]["holdMs"] == 220, "CLOCK_INPUT")

    try:
        root = h.lab.private(h.lab.private(store / "helmet") / "computations")
    except (OSError, ValueError) as exc:
        raise ValueError("CLOCK_HISTORY") from exc
    rows = []
    for level in range(1, 9):
        plan = dict(spec["plan"], rejump=True, courseLevel=level)
        report = _load(root, key, binding, dict(spec, plan=plan))
        if (report["status"] == "blocked" and report.get("code") == "JUMP_INCOMPLETE"
                and report["result"]["end"] == "UNRESOLVED"):
            # _record follows the exact unresolved parent and its own prior
            # contact. Missing, interrupted or invalid runs never qualify.
            report = _load(root, key, binding, dict(spec, plan=dict(plan, diversify=True)))
        result = report["result"]
        h.check(report["status"] == "observed" and result["end"] == "WON"
                and result["completed"] == 1 and result["replays"] == 2
                and result["level"] == level and result["hz"] == 120, "CLOCK_UNRESOLVED")
        rows.append(dict(level=level, seal=report["seal"], receipt=h.sha(h.canonical(report)),
                         frames=result["frames"], releases=result["releases"]))
    return rows
