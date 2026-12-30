"""Verify keyboard listener ownership against both previously sealed frame slices."""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_stride as stride  # noqa: E402

h, terrain = stride.h, stride.terrain
FIELDS = stride.FIELDS | {"strideRelease", "strideSeal"}
LIMIT = stride.LIMIT + 1024
_SCOPE = "terrain-walk-keys"
_STATIC = dict(status="static", readOnly=True, executed=False, accepted=False,
               submitted=False, rightsVerified=False, modelCalls=0)
_FIXED = dict(listeners=3, removals=3, handlers=2)
_COUNTS = {"bindings", "globals", "shared", "calls"}
_PIPE = """
import {readFileSync} from 'node:fs'
import {traceKeys} from './tools/helmet-walk-keys.mjs'
try {
  const out=traceKeys(JSON.parse(readFileSync(0,'utf8')))
  process.stdout.write(JSON.stringify(out))
} catch(e){
  const code=/^KEYS_[A-Z_]{1,43}$/.test(e?.message)?e.message:'KEYS_INPUT'
  process.stdout.write(JSON.stringify({code}))
  process.exitCode=2
}
"""


def resolve(request, proofs):
    """Only the traced inputs cross stdin. Neither a graph nor generated code is sent."""
    payload = {k: request[k] for k in ("height", "bindings", "ranges", "ports")}
    payload["proofs"] = proofs
    engine = h.lab.node(h.lab.ROOT)
    h.check(Path(engine).is_absolute(), "KEYS_RUNTIME")
    try:
        proc = subprocess.run(
            [engine, "--max-old-space-size=768", "--input-type=module", "-e", _PIPE],
            input=h.canonical(payload), cwd=h.lab.ROOT,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120,
        )
        h.check(0 < len(proc.stdout) <= 4096, "KEYS_PIPE")
        out = json.loads(proc.stdout.decode(), object_pairs_hook=h.unique)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        raise ValueError("KEYS_PIPE") from None
    if proc.returncode:
        if (proc.returncode == 2 and type(out) is dict and set(out) == {"code"}
                and type(out["code"]) is str and re.fullmatch("KEYS_[A-Z_]{1,43}", out["code"])):
            raise ValueError(out["code"])
        raise ValueError("KEYS_PIPE")
    h.check(
        type(out) is dict and set(out) == {*_FIXED, *_COUNTS, "proof"}
        and all(type(out[k]) is int and out[k] == n for k, n in _FIXED.items())
        and all(type(out[k]) is int and 0 <= out[k] <= 65535 for k in _COUNTS)
        and type(out["proof"]) is str and h.HEX.fullmatch(out["proof"]),
        "KEYS_RESULT",
    )
    return out


def handoff(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) == FIELDS, "SCOPE")
    h.require_hash(request["strideSeal"])
    older = request["strideRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    h.check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    # A controller may reuse its mapping between reads. Freeze the two expected values.
    snapshot = dict(binding=snapshot["binding"], patches=[])
    source = h.sha(h.canonical(request))
    try:
        # Recompile under the trusted controller and audit the entire frozen history.
        old = {k: request[k] for k in stride.FIELDS}
        prior = stride.handoff(store, key, older, old, guard, bind)
        h.check(type(prior) is dict and "units" in prior, "KEYS_HISTORY")
        rows = prior["units"]
        expected = dict(_STATIC, scope="terrain-stride", seal=request["strideSeal"], units=rows)
        h.check(h.canonical(prior) == h.canonical(expected) and bind([], False) == snapshot,
                "KEYS_HISTORY")
        stride._validate(rows, request["ports"])
        result = resolve(request, [row["proof"] for row in rows])
        seal = h.sha(h.canonical(dict(
            schema=1, project=key, release=release, scope=_SCOPE, identity=snapshot["binding"],
            request=source, stride=prior["seal"], result=result,
        )))
    finally:
        guard()
        h.check(bind([], False) == snapshot and h.sha(h.canonical(request)) == source, "CHANGED")
    return dict(_STATIC, scope=_SCOPE, seal=seal, **result)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
