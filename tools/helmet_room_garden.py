"""Verify the previous doorway evidence before observing the garden material."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_bloom as bloom  # noqa: E402
import helmet_room_gate as gate  # noqa: E402

controls, h, terrain = gate.controls, gate.h, gate.terrain
LIMIT = gate.LIMIT
FIELDS = gate.FIELDS | {"gateRelease", "gateSeal"}
_SCOPE = "room-garden"
_COUNTS = dict(gate._COUNTS, hedge=1, hedgeDrawn=1)


def _compare(frames, previous):
    if frames[-1] in frames[:-1]:
        return "ROOM_GARDEN_AFTER"
    if frames[-1] == previous["frames"][-1]:
        return "ROOM_GARDEN_PRIOR"
    return None


def _checked(result, previous):
    # Reject a repeated final frame before persisting this view. The common
    # recorder still validates all structures, counters and image dimensions.
    if type(result) is tuple and len(result) == 2:
        pictures = result[1]
        if type(pictures) is tuple and len(pictures) == 7 and all(
                type(p) is bytes and len(p) <= 9_000_000 for p in pictures):
            code = _compare([h.sha(p) for p in pictures], previous)
            if code:
                return code, None
    return result


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"gateSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["gateRelease"]
    terrain.trial._history(older, release)
    h.check(older != release, "ROOM_HISTORY")

    old = {k: request[k] for k in gate.FIELDS}
    old["audit"] = request["gateSeal"]
    prepared = gate._prepare(store, key, older, old, guard, bind)
    report = gate._ledger(*prepared, old, bind)
    h.check(report["status"] == "observed" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is True, "ROOM_HISTORY")

    base, snapshot, stable, prior, assets = prepared
    updated, files = controls._observer(assets, prior["files"], bloom.program)
    info = dict(prior, release=release, scope=_SCOPE, files=files,
                gateRelease=older, gateSeal=old["audit"])
    return base, snapshot, stable, info, updated, report["views"]


def _ledger(base, snapshot, stable, info, updated, views, request, bind):

    async def run(*args):
        results = await bloom.run(*args)
        if type(results) is not list or len(results) != len(views):
            return results
        return [_checked(pair, before) for pair, before in zip(results, views, strict=True)]

    result = controls._evidence(base, snapshot, stable, info, updated, request, bind,
                                scope=_SCOPE, run=run, layout=(7, _COUNTS))
    if "views" in result:
        for row, before in zip(result["views"], views, strict=True):
            if "frames" in row:
                code = _compare(row["frames"], before)
                if code:
                    raise ValueError(code)
    return result


def handoff(store, key, release, request, guard, bind):
    prepared = _prepare(store, key, release, request, guard, bind)
    return _ledger(*prepared, request, bind)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
