"""One private terrain edit on the same world as a verified density observation."""

import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density as density  # noqa: E402
import helmet_excavate_probe as excavate  # noqa: E402

h, terrain = density.h, density.terrain
FIELDS = density.FIELDS | {"densityRelease", "densitySeal"}
LIMIT = 9_004_096
_PIPE = """
import {readFileSync} from 'node:fs'
import {editSpec} from './tools/helmet-edit-source.mjs'
try {
  const {height,bindings}=JSON.parse(readFileSync(0,'utf8'))
  process.stdout.write(JSON.stringify(editSpec(height,bindings)))
}catch(e){
  const code=/^EDIT_[A-Z_]{1,31}$/.test(e?.message)?e.message:'EDIT_PARSE'
  process.stdout.write(JSON.stringify({code}))
  process.exitCode=2
}
"""


def resolve(height, bindings):
    """Derive the edit terms from sealed sources, never from caller-supplied method names."""
    node = h.lab.node(h.lab.ROOT)
    h.check(Path(node).is_absolute(), "EDIT_RUNTIME")
    proc = subprocess.run(
        [node, "--max-old-space-size=512", "--input-type=module", "-e", _PIPE],
        input=h.canonical(dict(height=height, bindings=bindings)), cwd=h.lab.ROOT,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"}, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=80)
    h.check(0 < len(proc.stdout) <= 4096, "EDIT_PIPE")
    try:
        out = json.loads(proc.stdout.decode(), object_pairs_hook=h.unique)
    except (ValueError, RecursionError):
        raise ValueError("EDIT_PIPE") from None
    h.check(type(out) is dict, "EDIT_PIPE")
    if proc.returncode:
        code = out.get("code")
        raise ValueError(code if set(out) == {"code"} and type(code) is str and
                         re.fullmatch("EDIT_[A-Z_]{1,31}", code) else "EDIT_PIPE")
    return out


def handoff(store, key, release, request, guard, bind):
    return _handoff(store, key, release, request, guard, bind)


def _handoff(store, key, release, request, guard, bind, *, rebuild=False):
    if rebuild:
        h.check(type(request) is dict and "audit" in request, "STRIKE_HISTORY")
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "SCOPE")
    for name in {"densitySeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["densityRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    h.check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])

    # Reuse only the three in-memory scripts returned by a read-only audit.
    # No earlier phase receives the new confirmation or the new audit seal.
    old = {k: request[k] for k in density.FIELDS}
    old["audit"] = request["densitySeal"]
    prior, scripts, roles, point, previous = density._handoff(
        store, key, older, old, guard, bind, rebuild=True)
    h.check(prior["status"] == "observed" and prior["scope"] == "density-contact" and
            prior["current"] is prior["verified"] is prior["readOnly"] is True and
            prior["release"] == older and prior["seal"] == old["audit"] and
            set(scripts) == {"host", "mesh", "detail"} and
            h.fingerprint(scripts) == prior["files"] and bind([], False) == snapshot,
            "EDIT_HISTORY")

    spec = resolve(request["height"], request["bindings"])
    phase = excavate.Phase(previous, spec)
    observer = phase.observer_digest()
    h.require_hash(observer)
    h.check(observer != previous.observer_digest(), "EDIT_OBSERVER")
    info = dict(schema=1, project=key, release=release, scope="terrain-edit",
                identity=snapshot["binding"], source=h.sha(h.canonical(request["height"])),
                densityRelease=older, densitySeal=prior["seal"], heightProof=request["proof"],
                bindings=h.sha(h.canonical(request["bindings"])), files=prior["files"],
                observer=observer)
    result = terrain._ledger(store, request, guard, bind, snapshot, info, scripts, roles, point,
                             ground=phase, rebuild=rebuild)
    if rebuild:
        report, scripts, roles, point = result
        return report, scripts, roles, point, phase
    return result


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
