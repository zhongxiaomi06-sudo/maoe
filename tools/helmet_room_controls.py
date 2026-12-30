"""Replay only a verified two-view room, with a separately sealed mouse plan."""

import asyncio
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_frame_store as frames  # noqa: E402
import helmet_room_display as display  # noqa: E402
import helmet_room_mouse as mouse  # noqa: E402
import helmet_terrain as terrain  # noqa: E402

h, view = display.h, display.view
check = h.check
LIMIT = 10_601_024
FIELDS = display.FIELDS | {"roomRelease", "roomSeal", "ids", "points"}
_COUNTS = dict(trusted=4, picks=4, highlights=3, restores=3, moves=1, arrivals=1, intermediate=1)
_LAYOUT = (5, _COUNTS)


def _summary(info, seal):
    return dict(seal=seal, release=info["release"], scope=info["scope"], privateOnly=True,
                files=info["files"], modelCalls=0, accepted=False, submitted=False)


def _claim(root, info):
    key = [info["project"], info["release"], info["original"]]
    return root / (h.sha(h.canonical(key)) + ".claim")


def _rebuild(base, common, request):
    # Reconstruct the exact schema-2 display manifest from a single assembly.
    # The earlier verifier checks its complete receipt, including both PNGs.
    payload = {k: request[k] for k in display.FIELDS}
    entries, paths, body = view.assemble(payload, common["original"].encode())
    previous = view.fingerprints(entries, paths, body)
    old = dict(common, release=request["roomRelease"], scope="room-display",
               schema=2, files=previous)
    raw = h.canonical(old)
    seal = h.sha(raw)
    check(seal == request["roomSeal"], "ROOM_HISTORY")
    root = h.lab.private(base / "rooms")
    check(h.regular(_claim(root, old), 64) == seal.encode(), "ROOM_HISTORY")
    prior = display._audit(root / seal, _summary(old, seal), raw)
    check(prior["status"] == "observed", "ROOM_HISTORY")

    return _observer((entries, paths, body), previous, mouse.program)


def _observer(assets, previous, program):
    entries, paths, body = assets
    script = program(body)
    check(type(script) is bytes and script and script != body, "ROOM_PROGRAM")
    files = view.fingerprints(entries, paths, script)
    check(files == dict(previous, observer=h.sha(script)), "ROOM_PROGRAM")
    return (entries, paths, script), files


def _names(size, count=5):
    return [f"{size[0]}-{i}.png" for i in range(count)]


def _row(size, sample, pictures, *, previous=None, layout=_LAYOUT):
    width, height = size
    if pictures is None:
        check(type(sample) is str and re.fullmatch("ROOM_[A-Z_]{1,40}", sample), "ROOM_RESULT")
        return dict(width=width, height=height, code=sample)
    check(type(sample) is dict and set(sample) == {"input", "draw"}, "ROOM_RESULT")
    view.validate(sample["draw"], size)
    check(sample["draw"]["alphaMaterials"] == 1, "ROOM_ALPHA")
    count, expected = layout
    counts = sample["input"]
    check(type(counts) is dict and counts == expected and
          all(type(v) is int for v in counts.values()), "ROOM_COUNTS")
    check(type(pictures) is tuple and len(pictures) == count, "ROOM_PNG")
    digests = [view.frame(image, size) for image in pictures]
    if previous is not None:
        check(len(set(digests)) == count and previous.isdisjoint(digests), "ROOM_EMBLEM_FRAMES")
    return dict(width=width, height=height, sample=sample, released=True, frames=digests)


def _record(folder, assets, ids, points, summary, *, run, previous, layout=_LAYOUT):
    try:
        results = asyncio.run(run(*assets, ids, points))
        check(type(results) is list and len(results) == len(view.VIEWS), "ROOM_RESULT")
    except Exception:
        results = [("ROOM_BROWSER", None)] * len(view.VIEWS)
    rows = []
    with frames.FrameStore(folder) as output:
        for size, result in zip(view.VIEWS, results, strict=True):
            # Invalid evidence in one view must not discard the other view or
            # leave an incomplete sequence of screenshots for the failed size.
            try:
                check(type(result) is tuple and len(result) == 2, "ROOM_RESULT")
                sample, pictures = result
                row = _row(size, sample, pictures, previous=previous, layout=layout)
            except Exception as exc:
                code = h.reason(exc)
                pictures = None
                row = _row(size, code if code.startswith("ROOM_") else "ROOM_RESULT", None)
            rows.append(row)
            if pictures is not None:
                for name, image in zip(_names(size, layout[0]), pictures, strict=True):
                    output.write(folder / name, image)
    data = display._report(summary, rows)
    h.save(folder / "report.json", data)
    h.save(folder / "receipt.sha256", h.sha(data).encode())


def _audit(folder, summary, raw, *, previous=None, layout=_LAYOUT):
    h.lab.private(folder)
    members = {"manifest.json", "report.json", "receipt.sha256"}
    check(h.regular(folder / "manifest.json", 4096) == raw, "ROOM_CHANGED")
    data = h.regular(folder / "report.json", 8192)
    check(h.regular(folder / "receipt.sha256", 64) == h.sha(data).encode(), "ROOM_CHANGED")
    report = json.loads(data, object_pairs_hook=h.unique)
    check(type(report) is dict and type(report.get("views")) is list, "ROOM_CHANGED")
    rows = []
    for size, row in zip(view.VIEWS, report["views"], strict=True):
        check(type(row) is dict, "ROOM_CHANGED")
        if "frames" in row:
            names = _names(size, layout[0])
            members.update(names)
            pictures = tuple(h.regular(folder / name, 9_000_000) for name in names)
            rows.append(_row(size, row.get("sample"), pictures, previous=previous, layout=layout))
        else:
            rows.append(_row(size, row.get("code"), None))
    check(display._report(summary, rows) == data and
          {f.name for f in folder.iterdir()} == members, "ROOM_CHANGED")
    return report


def _prepare(store, key, release, request, guard, bind):
    guard()
    check(type(request) is dict and set(request) in
          (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"roomSeal", "scopeProof", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    ids, points = request["ids"], request["points"]
    mouse.validate_plan(ids, points)
    terrain.trial._history(request["roomRelease"], release)
    base = h.lab.private(store / "helmet")
    pin = base / "original-scope.sha256"
    anchor = h.regular(pin, 64)
    check(anchor == request["scopeProof"].encode(), "ROOM_ANCHOR")
    snapshot = bind([], False)
    h.require_hash(snapshot["binding"])
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")

    def stable():
        guard()
        check(bind([], False) == snapshot and h.regular(pin, 64) == anchor, "ROOM_CHANGED")

    common = dict(project=key, identity=snapshot["binding"], original=anchor.decode(),
                  source=h.sha(h.canonical({k: request[k] for k in display.FIELDS})), views=view.VIEWS)
    assets, files = _rebuild(base, common, request)
    info = dict(common, schema=1, scope="room-controls", release=release, files=files,
                roomRelease=request["roomRelease"], roomSeal=request["roomSeal"],
                ids=h.sha(h.canonical(ids)), points=h.sha(h.canonical(points)))
    return base, snapshot, stable, info, assets


def _ledger(base, snapshot, stable, info, assets, request, bind, *, run, previous=None):
    scope = "room-controls" if previous is None else "room-emblems"
    return _evidence(base, snapshot, stable, info, assets, request, bind,
                     scope=scope, run=run, layout=_LAYOUT, previous=previous)


def _evidence(base, snapshot, stable, info, assets, request, bind, *,
              scope, run, layout, previous=None):
    # The entry point fixes scope, frame count and input counters for both
    # recording and replay. None of those rules come from the stored receipt.
    check(info["scope"] == scope, "ROOM_INPUT")
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = _summary(info, seal)
    stable()
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    check(request["confirm" if start else "audit"] == seal, "ROOM_CHANGED")
    root = h.lab.private(base / scope, start)
    folder, claim = root / seal, _claim(root, info)
    if start:
        check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        check(bind([], True) == snapshot, "ROOM_CHANGED")
        stable()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        st = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        _record(folder, assets, request["ids"], request["points"], summary,
                run=run, previous=previous, layout=layout)
        check(os.path.samestat(st, h.lab.private(folder).stat()), "ROOM_CHANGED")
    check(h.regular(claim, 64) == seal.encode(), "ROOM_CHANGED")
    report = _audit(folder, summary, raw, previous=previous, layout=layout)
    stable()
    return dict(report, current=True, verified=True, readOnly=not start)


def handoff(store, key, release, request, guard, bind):
    prepared = _prepare(store, key, release, request, guard, bind)
    return _ledger(*prepared, request, bind, run=mouse.run)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
