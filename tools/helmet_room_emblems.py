"""Observe emblems only after auditing the original room and mouse evidence."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_badges as badges  # noqa: E402
import helmet_room_controls as controls  # noqa: E402

h, terrain = controls.h, controls.terrain
LIMIT = 10_602_048
FIELDS = controls.FIELDS | {"controlsRelease", "controlsSeal"}


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"controlsSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["controlsRelease"]
    terrain.trial._history(older, release)

    # No pending confirmation or new plan may reach the earlier ledger.
    old = {k: request[k] for k in controls.FIELDS}
    old["audit"] = request["controlsSeal"]
    base, snapshot, stable, prior, assets = controls._prepare(store, key, older, old, guard, bind)
    report = controls._ledger(base, snapshot, stable, prior, assets, old, bind, run=controls.mouse.run)
    h.check(report["status"] == "observed" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is True, "ROOM_HISTORY")
    previous = frozenset(d for row in report["views"] for d in row["frames"])

    updated, files = controls._observer(assets, prior["files"], badges.program)
    info = dict(prior, release=release, scope="room-emblems", files=files,
                controlsRelease=older, controlsSeal=old["audit"])
    return base, snapshot, stable, info, updated, previous


def handoff(store, key, release, request, guard, bind):
    base, snapshot, stable, info, updated, previous = _prepare(store, key, release, request, guard, bind)
    return controls._ledger(base, snapshot, stable, info, updated, request, bind,
                            run=badges.run, previous=previous)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
