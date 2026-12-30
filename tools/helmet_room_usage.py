"""Seal six room frames only after replaying display, controls and emblem evidence."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_actions as actions  # noqa: E402
import helmet_room_emblems as emblems  # noqa: E402

controls, h, terrain = emblems.controls, emblems.h, emblems.terrain
LIMIT = 12_000_000
FIELDS = emblems.FIELDS | {"emblemsRelease", "emblemsSeal", "usage", "usageProof"}
_SCOPE = "room-usage"
_COUNTS = dict(trusted=5, picks=5, approaches=5, moves=5, restores=5, rejected=2,
               resizes=2, removed=1, arrivals=5)


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"emblemsSeal", "usageProof", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["emblemsRelease"]
    terrain.trial._history(older, release)

    # Recreate the previous payload without forwarding any new action or confirmation.
    old = {k: request[k] for k in emblems.FIELDS}
    old["audit"] = request["emblemsSeal"]
    base, snapshot, stable, prior, assets, previous = emblems._prepare(
        store, key, older, old, guard, bind)
    report = controls._ledger(base, snapshot, stable, prior, assets, old, bind,
                              run=emblems.badges.run, previous=previous)
    h.check(report["status"] == "observed" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is True, "ROOM_HISTORY")

    proof = request["usageProof"]
    handler = actions.script(request["scene"], request["ids"], request["usage"], proof)
    h.check(type(handler) is bytes and handler, "ROOM_PROGRAM")
    updated, files = controls._observer(assets, prior["files"],
                                       lambda body: actions.program(body, handler))
    info = dict(prior, release=release, scope=_SCOPE, files=files,
                emblemsRelease=older, emblemsSeal=old["audit"], usageProof=proof)
    return base, snapshot, stable, info, updated


def _ledger(base, snapshot, stable, info, updated, request, bind):
    # A rejected action may leave pixels unchanged. Keep all six frames in order.
    return controls._evidence(base, snapshot, stable, info, updated, request, bind,
                              scope=_SCOPE, run=actions.run, layout=(6, _COUNTS))


def handoff(store, key, release, request, guard, bind):
    prepared = _prepare(store, key, release, request, guard, bind)
    return _ledger(*prepared, request, bind)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
