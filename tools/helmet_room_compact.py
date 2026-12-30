"""Observe two smaller desktop windows against an already retained story."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_story as story  # noqa: E402

h, play, terrain = story.h, story.play, story.terrain
LIMIT = story.LIMIT + 1024
FIELDS = story.FIELDS | {"storyRelease", "storySeal"}
VIEWS = ((1280, 720), (1440, 900))
_SCOPE = "room-compact"


def _taps(points):
    # Map the entire verified route, including both fixed garden picks.
    # Integer arithmetic rounds an exact half CSS pixel upwards on each axis.
    groups = []
    for source, target, group in zip(story.view.VIEWS, VIEWS, points, strict=True):
        route = play.taps(source, group)
        scaled = tuple(tuple((2 * p * dst + src) // (2 * src)
                             for p, src, dst in zip(point, source, target, strict=True))
                       for point in route)
        h.check(len(scaled) == 8 and all(0 < x < target[0] and 0 < y < target[1]
                                         for x, y in scaled), "ROOM_POINTS")
        groups.append(scaled)
    return tuple(groups)


async def _run(files, ids, points):
    play.actions.mouse.validate_plan(ids, points)
    return await play._drive(files, VIEWS, _taps(points))


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"storySeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["storyRelease"]
    terrain.trial._history(older, release)
    h.check(older != release, "ROOM_HISTORY")

    # Audit the original ten frames per size and verify the retained trial
    # against the exact rebuilt archive before allocating a separate claim.
    old = {k: request[k] for k in story.FIELDS}
    old["audit"] = request["storySeal"]
    prepared = story._prepare(store, key, older, old, guard, bind)
    report = story._ledger(store, *prepared, old, bind, scope=story._SCOPE,
                           views=story.view.VIEWS, run=play.run)
    h.check(report["status"] == "observed" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is
            report["retained"] is True, "ROOM_HISTORY")
    base, snapshot, stable, prior, files, blob = prepared
    info = dict(prior, release=release, scope=_SCOPE, views=VIEWS, storyRelease=older,
                storySeal=old["audit"], storyTrial=report["trial"],
                taps=h.sha(h.canonical(_taps(request["points"]))))
    return base, snapshot, stable, info, files, blob


def handoff(store, key, release, request, guard, bind):
    prepared = _prepare(store, key, release, request, guard, bind)
    return story._ledger(store, *prepared, request, bind, scope=_SCOPE, views=VIEWS, run=_run)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
