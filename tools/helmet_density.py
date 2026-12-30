"""Compare the original seven-argument query and the original terrain contact."""

import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density_probe as density  # noqa: E402
import helmet_ground as ground  # noqa: E402

h, terrain = ground.h, ground.terrain
FIELDS = ground.FIELDS | {"groundRelease", "groundSeal", "bindings"}
_PIPE = """
import {readFileSync} from 'node:fs'
import {densitySource} from './tools/helmet-density-source.mjs'
try {
  const {height,bindings}=JSON.parse(readFileSync(0,'utf8'))
  process.stdout.write(JSON.stringify(densitySource(height,bindings)))
}catch(e){
  const code=/^DENSITY_[A-Z_]{1,31}$/.test(e?.message)?e.message:'DENSITY_PARSE'
  process.stdout.write(JSON.stringify({code}))
  process.exitCode=2
}
"""


def resolve(height, bindings):
    node = h.lab.node(h.lab.ROOT)
    h.check(Path(node).is_absolute(), "DENSITY_RUNTIME")
    proc = subprocess.run(
        [node, "--max-old-space-size=512", "--input-type=module", "-e", _PIPE],
        input=h.canonical(dict(height=height, bindings=bindings)), cwd=h.lab.ROOT,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"}, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=80)
    h.check(0 < len(proc.stdout) <= 1024, "DENSITY_PIPE")
    out = json.loads(proc.stdout, object_pairs_hook=h.unique)
    h.check(type(out) is dict, "DENSITY_PIPE")
    if proc.returncode:
        code = out.get("code")
        raise ValueError(code if type(code) is str and re.fullmatch(
            "DENSITY_[A-Z_]{1,31}", code) else "DENSITY_PIPE")
    return density.Phase(out)


def handoff(store, key, release, request, guard, bind):
    return _handoff(store, key, release, request, guard, bind)


def _handoff(store, key, release, request, guard, bind, *, rebuild=False):
    if rebuild:
        h.check(type(request) is dict and "audit" in request, "LANDSCAPE_HISTORY")
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "SCOPE")
    for field in {"groundSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[field])
    pins = request["bindings"]
    h.check(type(pins) is list and len(pins) == 7, "DENSITY_BINDINGS")
    for pin in pins:
        h.require_hash(pin)
    h.check(len(set(pins)) == 7, "DENSITY_BINDINGS")
    older = request["groundRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    h.check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    old = {k: request[k] for k in ground.FIELDS}
    old["audit"] = request["groundSeal"]
    prior, scripts, roles, point = ground._handoff(store, key, older, old, guard, bind, rebuild=True)
    h.check(prior["status"] == "observed" and prior["scope"] == "ground-contact" and
            prior["readOnly"] is prior["verified"] is True and prior["seal"] == old["audit"] and
            h.fingerprint(scripts) == prior["files"] and bind([], False) == snapshot,
            "DENSITY_HISTORY")
    phase = resolve(request["height"], pins)
    info = dict(schema=1, project=key, release=release, scope="density-contact",
                identity=snapshot["binding"], source=h.sha(h.canonical(request["height"])),
                groundRelease=older, groundSeal=prior["seal"], heightProof=request["proof"],
                bindings=h.sha(h.canonical(pins)), files=prior["files"], observer=phase.observer_digest())
    result = terrain._ledger(store, request, guard, bind, snapshot, info, scripts, roles, point,
                             ground=phase, rebuild=rebuild)
    if rebuild:
        report, scripts, roles, point = result
        return report, scripts, roles, point, phase
    return result


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=9_003_072))
