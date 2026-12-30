"""Allow the endpoint binding only after two verified terminal pick failures."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_ending as ending  # noqa: E402
import helmet_room_visitor as visitor  # noqa: E402

controls, h, terrain = ending.controls, ending.h, ending.terrain
LIMIT = ending.LIMIT
FIELDS = ending.FIELDS | {"endingRelease", "endingSeal"}
_SCOPE = "room-endpoint"
_COUNTS = dict(ending._COUNTS, bound=1, unbound=1, meshHit=1)


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"endingSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["endingRelease"]
    terrain.trial._history(older, release)
    h.check(older != release, "ROOM_HISTORY")

    old = {k: request[k] for k in ending.FIELDS}
    old["audit"] = request["endingSeal"]
    prepared, garden = ending._prepare(store, key, older, old, guard, bind)
    report = ending._ledger(*prepared, old, bind)
    expected = [dict(width=w, height=hgt, code="ROOM_MEET_PICK")
                for w, hgt in controls.view.VIEWS]
    h.check(report["status"] == "blocked" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is True and
            len(expected) == 2 and report["views"] == expected, "ROOM_HISTORY")

    # The visitor installs its own meet hook. Reuse the audited garden script,
    # and reject both the unchanged garden and the old failed observer.
    base, snapshot, stable, prior, _ = prepared
    updated, files = controls._observer(garden, prior["files"], visitor.program)
    h.check(files["observer"] != prior["files"]["observer"], "ROOM_PROGRAM")
    info = dict(prior, release=release, scope=_SCOPE, files=files,
                endingRelease=older, endingSeal=old["audit"])
    return base, snapshot, stable, info, updated


def _ledger(base, snapshot, stable, info, updated, request, bind):
    return ending._ledger(base, snapshot, stable, info, updated, request, bind,
                          scope=_SCOPE, counts=_COUNTS, runner=visitor.run)


def handoff(store, key, release, request, guard, bind):
    prepared = _prepare(store, key, release, request, guard, bind)
    return _ledger(*prepared, request, bind)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
