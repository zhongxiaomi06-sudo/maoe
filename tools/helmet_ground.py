"""Private check of the original support geometry above an audited terrain."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_ground_probe as ground  # noqa: E402
import helmet_terrain as terrain  # noqa: E402

h = terrain.h
BASE = {"height", "proof", "loadRelease", "loadSeal"}
FIELDS = BASE | {"terrainRelease", "terrainSeal"}


def handoff(store, key, release, request, guard, bind):
    return _handoff(store, key, release, request, guard, bind)


def _handoff(store, key, release, request, guard, bind, *, rebuild=False):
    if rebuild:
        h.check(type(request) is dict and "audit" in request, "DENSITY_HISTORY")
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "SCOPE")
    for field in set(request) - BASE - {"terrainRelease"}:
        h.require_hash(request[field])
    older = request["terrainRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    h.check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    old = {k: request[k] for k in BASE}
    old["audit"] = request["terrainSeal"]
    prior, scripts, roles, point = terrain._handoff(store, key, older, old, guard, bind, rebuild=True)
    h.check(prior["status"] == "observed" and prior["scope"] == "terrain-start"
            and prior["readOnly"] is prior["verified"] is True and prior["seal"] == old["audit"]
            and h.fingerprint(scripts) == prior["files"] and bind([], False) == snapshot,
            "TERRAIN_HISTORY")
    linked = ground.link(scripts)
    info = dict(schema=1, project=key, release=release, scope="ground-contact",
                identity=snapshot["binding"], source=h.sha(h.canonical(request["height"])),
                terrainRelease=older, terrainSeal=prior["seal"], heightProof=request["proof"],
                files=h.fingerprint(linked), observer=ground.observer_digest())
    return terrain._ledger(store, request, guard, bind, snapshot, info, linked, roles, point,
                           ground=True, rebuild=rebuild)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff))
