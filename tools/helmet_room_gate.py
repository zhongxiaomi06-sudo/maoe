"""Require a complete usage receipt before observing the room's sixth click."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_passage as passage  # noqa: E402
import helmet_room_usage as usage  # noqa: E402

controls, h, terrain = usage.controls, usage.h, usage.terrain
LIMIT = usage.LIMIT
FIELDS = usage.FIELDS | {"usageRelease", "usageSeal"}
_SCOPE = "room-gate"
_COUNTS = dict(usage._COUNTS, trusted=6, picks=6, approaches=6, moves=6, restores=6,
               opened=1, entered=1, secondModel=1)


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"usageSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["usageRelease"]
    terrain.trial._history(older, release)
    h.check(older != release, "ROOM_HISTORY")

    # Rebuild the six-frame observer once. Earlier stages receive only audit
    # requests and must verify before the door driver can be attached.
    old = {k: request[k] for k in usage.FIELDS}
    old["audit"] = request["usageSeal"]
    prepared = usage._prepare(store, key, older, old, guard, bind)
    report = usage._ledger(*prepared, old, bind)
    h.check(report["status"] == "observed" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is True, "ROOM_HISTORY")

    base, snapshot, stable, prior, assets = prepared
    updated, files = controls._observer(assets, prior["files"], passage.program)
    info = dict(prior, release=release, scope=_SCOPE, files=files,
                usageRelease=older, usageSeal=old["audit"])
    return base, snapshot, stable, info, updated


def _ledger(base, snapshot, stable, info, updated, request, bind):
    result = controls._evidence(base, snapshot, stable, info, updated, request, bind,
                                scope=_SCOPE, run=passage.run, layout=(7, _COUNTS))
    # The original two rejections can leave identical frames. Only the final
    # transition must produce a new frame, as checked during live capture.
    for row in result.get("views", ()):
        if "frames" in row:
            frames = row["frames"]
            h.check(frames[-1] not in frames[:-1], "ROOM_GATE_AFTER")
    return result


def handoff(store, key, release, request, guard, bind):
    prepared = _prepare(store, key, release, request, guard, bind)
    return _ledger(*prepared, request, bind)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
