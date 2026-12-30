"""Observe the original endpoint only after a complete garden audit."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_garden as garden  # noqa: E402
import helmet_room_meet as meet  # noqa: E402

controls, h, terrain = garden.controls, garden.h, garden.terrain
LIMIT = garden.LIMIT
FIELDS = garden.FIELDS | {"gardenRelease", "gardenSeal"}
_SCOPE = "room-ending"
_COUNTS = dict(garden._COUNTS, trusted=7, picks=7, approaches=7, moves=7,
               restores=7, arrivals=6, ended=1)


def _duplicate(frames):
    # Compare PNG bytes on capture and their verified hashes on audit. Only
    # the current run matters: the garden can match the preceding release.
    return frames[6] in frames[:6] or frames[7] in frames[:7]


def _checked(results):
    if type(results) is not list or len(results) != len(controls.view.VIEWS):
        return results
    checked = []
    for result in results:
        if type(result) is tuple and len(result) == 2:
            pics = result[1]
            if (type(pics) is tuple and len(pics) == 8 and
                    all(type(p) is bytes for p in pics) and _duplicate(pics)):
                result = ("ROOM_ENDING_REPEAT", None)
        checked.append(result)
    return checked


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"gardenSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["gardenRelease"]
    terrain.trial._history(older, release)
    h.check(older != release, "ROOM_HISTORY")

    old = {k: request[k] for k in garden.FIELDS}
    old["audit"] = request["gardenSeal"]
    prepared = garden._prepare(store, key, older, old, guard, bind)
    report = garden._ledger(*prepared, old, bind)
    h.check(report["status"] == "observed" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is True, "ROOM_HISTORY")

    base, snapshot, stable, prior, assets, _ = prepared
    updated, files = controls._observer(assets, prior["files"], meet.program)
    info = dict(prior, release=release, scope=_SCOPE, files=files,
                gardenRelease=older, gardenSeal=old["audit"])
    return (base, snapshot, stable, info, updated), assets


def _ledger(base, snapshot, stable, info, updated, request, bind, *,
            scope=_SCOPE, counts=_COUNTS, runner=None):
    async def run(*args):
        return _checked(await (meet.run if runner is None else runner)(*args))

    result = controls._evidence(base, snapshot, stable, info, updated, request, bind,
                                scope=scope, run=run, layout=(8, counts))
    for row in result.get("views", ()):
        if "frames" in row:
            h.check(not _duplicate(row["frames"]), "ROOM_ENDING_REPEAT")
    return result


def handoff(store, key, release, request, guard, bind):
    prepared, _ = _prepare(store, key, release, request, guard, bind)
    return _ledger(*prepared, request, bind)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
