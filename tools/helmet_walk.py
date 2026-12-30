"""Read-only inspection of the original frame behind a verified density contact."""

import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_excavate as excavate  # noqa: E402

h, terrain, density = excavate.h, excavate.terrain, excavate.density
FIELDS = excavate.FIELDS | {"ranges"}
LIMIT = excavate.LIMIT + 1024
_SCOPE = "terrain-walk"
_COUNTS = dict(statements=80, parameters=2, arguments=2, ground=21,
               collision=27, update=29, camera=43)
_PIPE = """
import {readFileSync} from 'node:fs'
import {walkSource} from './tools/helmet-walk-source.mjs'
try {
  const {height,bindings,ranges}=JSON.parse(readFileSync(0,'utf8'))
  process.stdout.write(JSON.stringify(await walkSource(height,bindings,ranges)))
}catch(e){
  const code=/^WALK_[A-Z_]{1,43}$/.test(e?.message)?e.message:'WALK_PARSE'
  process.stdout.write(JSON.stringify({code}))
  process.exitCode=2
}
"""


def _ranges(ranges):
    h.check(type(ranges) is list and len(ranges) == 2 and
            all(type(v) is str and h.HEX.fullmatch(v) for v in ranges)
            and ranges[0] != ranges[1], "WALK_RANGES")


def _validate(out, ranges):
    h.check(type(out) is dict and set(out) == {*_COUNTS, "spans", "proof"} and
            all(type(out[k]) is int and out[k] == v for k, v in _COUNTS.items()) and
            type(out["proof"]) is str and h.HEX.fullmatch(out["proof"]), "WALK_RESULT")
    spans = out["spans"]
    h.check(type(spans) is list and len(spans) == 2, "WALK_SPANS")
    for span, count, digest in zip(spans, (29, 43), ranges, strict=True):
        h.check(type(span) is dict and set(span) == {"count", "outer", "globals", "writes", "sha256"}
                and type(span["count"]) is int and span["count"] == count
                and span["sha256"] == digest
                and all(type(span[k]) is int and 0 <= span[k] <= LIMIT
                        for k in ("outer", "globals", "writes")), "WALK_SPANS")


def resolve(height, bindings, ranges):
    """Pass data through stdin only. The parser, arguments and working directory are fixed."""
    _ranges(ranges)
    node = h.lab.node(h.lab.ROOT)
    h.check(Path(node).is_absolute(), "WALK_RUNTIME")
    try:
        proc = subprocess.run(
            [node, "--max-old-space-size=512", "--input-type=module", "-e", _PIPE],
            input=h.canonical(dict(height=height, bindings=bindings, ranges=ranges)),
            cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=80)
        h.check(0 < len(proc.stdout) <= 4096, "WALK_PIPE")
        out = json.loads(proc.stdout.decode(), object_pairs_hook=h.unique)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        raise ValueError("WALK_PIPE") from None
    if proc.returncode:
        if type(out) is dict and set(out) == {"code"} and type(out["code"]) is str and \
                re.fullmatch("WALK_[A-Z_]{1,43}", out["code"]):
            raise ValueError(out["code"])
        raise ValueError("WALK_PIPE")
    _validate(out, ranges)
    return out


def handoff(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) == FIELDS, "SCOPE")
    ranges = request["ranges"]
    _ranges(ranges)
    h.require_hash(request["densitySeal"])
    older = request["densityRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    h.check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    source = h.sha(h.canonical(request))
    try:
        # Rebuild only to verify the exact three audited bytestrings. Neither
        # the old scripts nor the observer are launched or handed to the parser.
        old = {k: request[k] for k in density.FIELDS}
        old["audit"] = request["densitySeal"]
        prior, scripts, _, _, _ = density._handoff(
            store, key, older, old, guard, bind, rebuild=True)
        h.check(prior["status"] == "observed" and prior["scope"] == "density-contact" and
                prior["current"] is prior["verified"] is prior["readOnly"] is True and
                prior["release"] == older and prior["seal"] == old["audit"] and
                set(scripts) == {"host", "mesh", "detail"} and
                h.fingerprint(scripts) == prior["files"] and bind([], False) == snapshot,
                "WALK_HISTORY")
        result = resolve(request["height"], request["bindings"], ranges)
        seal = h.sha(h.canonical(dict(schema=1, project=key, release=release, scope=_SCOPE,
                                     identity=snapshot["binding"], request=source,
                                     files=prior["files"], result=result)))
    finally:
        guard()
        h.check(bind([], False) == snapshot and h.sha(h.canonical(request)) == source, "CHANGED")
    return dict(status="static", scope=_SCOPE, seal=seal, readOnly=True, executed=False,
                accepted=False, submitted=False, rightsVerified=False, modelCalls=0, **result)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
