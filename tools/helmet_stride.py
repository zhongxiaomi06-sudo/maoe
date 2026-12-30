"""Compile the two verified frame slices in memory, never run the emitted project."""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_walk as walk  # noqa: E402

h, terrain = walk.h, walk.terrain
FIELDS = walk.FIELDS | {"walkRelease", "walkSeal", "graph", "graphProof", "portsProof", "ports"}
LIMIT = walk.LIMIT + 8_003_072
_SCOPE = "terrain-stride"
_COUNTS = {
    "count",
    "modules",
    "statements",
    "vars",
    "functions",
    "classes",
    "bindings",
    "redirects",
    "globals",
    "world",
    "host",
    "bridge",
    "packages",
    "calls",
    "bytes",
}
_PIPE = """
import {readFileSync} from 'node:fs'
import {buildStride} from './tools/helmet-walk-link.mjs'
try {
  const out=buildStride(JSON.parse(readFileSync(0,'utf8'))).map(item=>item.summary)
  process.stdout.write(JSON.stringify(out))
} catch(e){
  const code=/^STRIDE_[A-Z_]{1,31}$/.test(e?.message)?e.message:'STRIDE_INPUT'
  process.stdout.write(JSON.stringify({code}))
  process.exitCode=2
}
"""


def _validate(rows, ports):
    h.check(type(rows) is list and len(rows) == 2, "STRIDE_RESULT")
    for row, total in zip(rows, (29, 43), strict=True):
        h.check(
            type(row) is dict
            and set(row) == _COUNTS | {"sha256", "proof"}
            and all(type(row[k]) is int and 0 <= row[k] <= 8_000_000 for k in _COUNTS)
            and row["count"] == total
            and row["world"] == 1
            and 1 <= row["modules"] <= 128
            and 0 < row["bytes"] <= 4_000_000
            and row["redirects"] <= row["bindings"]
            and row["bridge"] <= len(ports)
            and row["statements"] <= min(512, row["vars"] + row["functions"] + row["classes"])
            and row["calls"] > 0,
            "STRIDE_RESULT",
        )
        h.require_hash(row["proof"])
        h.require_hash(row["sha256"])
    h.check(
        len({r[k] for r in rows for k in ("sha256", "proof")}) == 4
        and all(rows[0][k] <= rows[1][k] for k in _COUNTS - {"bytes"}),
        "STRIDE_RESULT",
    )


def resolve(request, proof):
    ports = request["ports"]
    payload = {k: request[k] for k in ("height", "bindings", "ranges", "graph", "ports")}
    payload["proofs"] = [proof, request["graphProof"], request["portsProof"]]
    engine = h.lab.node(h.lab.ROOT)
    h.check(Path(engine).is_absolute(), "STRIDE_RUNTIME")
    try:
        proc = subprocess.run(
            [engine, "--max-old-space-size=768", "--input-type=module", "-e", _PIPE],
            input=h.canonical(payload),
            cwd=h.lab.ROOT,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=120,
        )
        h.check(0 < len(proc.stdout) <= 4096, "STRIDE_PIPE")
        rows = json.loads(proc.stdout.decode(), object_pairs_hook=h.unique)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        raise ValueError("STRIDE_PIPE") from None
    if proc.returncode:
        if (
            type(rows) is dict
            and set(rows) == {"code"}
            and type(rows["code"]) is str
            and re.fullmatch("STRIDE_[A-Z_]{1,31}", rows["code"])
        ):
            raise ValueError(rows["code"])
        raise ValueError("STRIDE_PIPE")
    _validate(rows, ports)
    return rows


def handoff(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) == FIELDS, "SCOPE")
    for k in ("walkSeal", "graphProof", "portsProof"):
        h.require_hash(request[k])
    older = request["walkRelease"]
    terrain.trial._history(older, release)
    ports = request["ports"]
    h.check(
        type(ports) is list
        and len(ports) <= 64
        and all(type(i) is int and 1 <= i <= 128 for i in ports)
        and ports == sorted(set(ports)),
        "STRIDE_PORTS",
    )
    h.check(
        type(request["graph"]) is dict
        and set(request["graph"]) == {"entry", "host", "files", "sha256", "aliases"}
        and len(h.canonical(request["graph"])) <= 8_000_000,
        "STRIDE_GRAPH",
    )
    snapshot = bind([], False)
    h.check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    source = h.sha(h.canonical(request))
    try:
        prior = walk.handoff(store, key, older, {k: request[k] for k in walk.FIELDS}, guard, bind)
        h.check(
            prior["status"] == "static"
            and prior["scope"] == "terrain-walk"
            and prior["readOnly"] is True
            and prior["executed"] is prior["accepted"] is False
            and prior["seal"] == request["walkSeal"]
            and bind([], False) == snapshot,
            "STRIDE_HISTORY",
        )
        h.require_hash(prior["proof"])
        rows = resolve(request, prior["proof"])
        seal = h.sha(
            h.canonical(
                dict(
                    schema=1,
                    project=key,
                    release=release,
                    scope=_SCOPE,
                    identity=snapshot["binding"],
                    request=source,
                    walk=prior["seal"],
                    units=rows,
                )
            )
        )
    finally:
        guard()
        h.check(bind([], False) == snapshot and h.sha(h.canonical(request)) == source, "CHANGED")
    return dict(
        status="static",
        scope=_SCOPE,
        seal=seal,
        readOnly=True,
        executed=False,
        accepted=False,
        submitted=False,
        rightsVerified=False,
        modelCalls=0,
        units=rows,
    )


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
