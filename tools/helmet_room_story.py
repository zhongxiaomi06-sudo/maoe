"""Seal, observe and retain one private room story after a verified endpoint."""

import asyncio
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_endpoint as endpoint  # noqa: E402
import helmet_room_play as play  # noqa: E402
import helmet_trial_store as storage  # noqa: E402

controls, h, terrain = endpoint.controls, endpoint.h, endpoint.terrain
view = controls.view
LIMIT = endpoint.LIMIT
FIELDS = endpoint.FIELDS | {"endpointRelease", "endpointSeal"}
_SCOPE = "room-story"
_REQUIRED = {"index.html", "story.js", "three.txt", "meshopt.txt"}
_COUNTS = dict(trusted=8, picks=8, moves=8, restores=8, arrivals=7, rejected=2,
               opened=1, entered=1, ended=1, meshHit=1, cleared=1, results=1,
               restarted=1, released=2, boots=2)
_FRAMES = 10


def _build(assets, decoder):
    files = play.assemble(assets, decoder)
    h.check(type(files) is dict and len(files) == 24 and _REQUIRED <= files.keys(), "ROOM_STORY_FILES")
    blob = h.archive.package(files)
    h.check(h.archive.verify_package(blob) == files, "ROOM_STORY_ARCHIVE")
    return files, blob


def _prepare(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    for name in {"endpointSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[name])
    older = request["endpointRelease"]
    terrain.trial._history(older, release)
    h.check(older != release, "ROOM_HISTORY")

    old = {k: request[k] for k in endpoint.FIELDS}
    old["audit"] = request["endpointSeal"]
    prepared = endpoint._prepare(store, key, older, old, guard, bind)
    report = endpoint._ledger(*prepared, old, bind)
    h.check(report["status"] == "observed" and report["seal"] == old["audit"] and
            report["current"] is report["verified"] is report["readOnly"] is True and
            len(report["views"]) == len(view.VIEWS) == 2, "ROOM_HISTORY")

    base, snapshot, stable, prior, assets = prepared
    files, blob = _build(assets, request["decoder"])
    h.check(view.fingerprints(*assets) == prior["files"], "ROOM_STORY_CHANGED")
    info = dict(prior, release=release, scope=_SCOPE, endpointRelease=older,
                endpointSeal=old["audit"], endpointFiles=prior["files"],
                files=h.fingerprint(files), zip=h.sha(blob), bytes=len(blob))
    return base, snapshot, stable, info, files, blob


def _row(size, sample, pictures):
    width, height = size
    if pictures is None:
        h.check(type(sample) is str and re.fullmatch("ROOM_[A-Z_]{1,40}", sample), "ROOM_RESULT")
        return dict(width=width, height=height, code=sample)
    h.check(type(sample) is dict and sample == _COUNTS and
            all(type(v) is int for v in sample.values()), "ROOM_COUNTS")
    h.check(type(pictures) is tuple and len(pictures) == _FRAMES, "ROOM_PNG")
    digests = [view.frame(png, size) for png in pictures]
    # The restart may reproduce the opening. Compare only the three transitions.
    h.check(all(digests[i-1] != digests[i] for i in (7, 8, 9)), "ROOM_STORY_REPEAT")
    return dict(width=width, height=height, sample=sample, released=True, frames=digests)


def _record(folder, summary, files, request, *, views, run):
    try:
        results = asyncio.run(run(files.copy(), request["ids"], request["points"]))
        h.check(type(results) is list and len(results) == len(views), "ROOM_RESULT")
    except Exception:
        results = [("ROOM_BROWSER", None)] * len(views)
    rows = []
    with controls.frames.FrameStore(folder) as output:
        for size, result in zip(views, results, strict=True):
            try:
                h.check(type(result) is tuple and len(result) == 2, "ROOM_RESULT")
                sample, pictures = result
                row = _row(size, sample, pictures)
            except Exception as exc:
                code = h.reason(exc)
                pictures = None
                row = _row(size, code if code.startswith("ROOM_") else "ROOM_RESULT", None)
            rows.append(row)
            if pictures is not None:
                for name, image in zip(controls._names(size, _FRAMES), pictures, strict=True):
                    output.write(folder / name, image)
    data = controls.display._report(summary, rows)
    h.save(folder / "report.json", data)
    h.save(folder / "receipt.sha256", h.sha(data).encode())


def _audit(folder, summary, raw, *, views):
    h.lab.private(folder)
    members = {"manifest.json", "report.json", "receipt.sha256"}
    h.check(h.regular(folder / "manifest.json", 65536) == raw, "ROOM_CHANGED")
    data = h.regular(folder / "report.json", 8192)
    digest = h.sha(data)
    h.check(h.regular(folder / "receipt.sha256", 64) == digest.encode(), "ROOM_CHANGED")
    report = json.loads(data, object_pairs_hook=h.unique)
    h.check(type(report) is dict and type(report.get("views")) is list, "ROOM_CHANGED")
    rows = []
    for size, row in zip(views, report["views"], strict=True):
        h.check(type(row) is dict, "ROOM_CHANGED")
        if "frames" in row:
            names = controls._names(size, _FRAMES)
            members.update(names)
            pictures = tuple(h.regular(folder / name, 9_000_000) for name in names)
            rows.append(_row(size, row.get("sample"), pictures))
        else:
            rows.append(_row(size, row.get("code"), None))
    h.check(controls.display._report(summary, rows) == data and
            {f.name for f in folder.iterdir()} == members, "ROOM_CHANGED")
    return report, digest


def _retain(store, info, seal, digest, blob, *, create):
    metadata = dict(schema=1, scope=info["scope"], release=info["release"], seal=seal,
                    observation=digest, zip=info["zip"], bytes=info["bytes"], files=info["files"],
                    privateOnly=True, accepted=False, submitted=False, rightsVerified=False,
                    executed=False, modelCalls=0)
    token = h.sha(h.canonical(metadata))
    storage.persist(store, token, metadata, blob, create=create)
    return token


def handoff(store, key, release, request, guard, bind):
    prepared = _prepare(store, key, release, request, guard, bind)
    return _ledger(store, *prepared, request, bind, scope=_SCOPE, views=view.VIEWS, run=play.run)


def _ledger(store, base, snapshot, stable, info, files, blob, request, bind, *, scope, views, run):
    h.check(info["scope"] == scope and info["views"] == views and len(views) == 2, "ROOM_INPUT")
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(seal=seal, release=info["release"], scope=scope, sha256=info["zip"],
                   bytes=len(blob), files=len(files), privateOnly=True, modelCalls=0,
                   rightsVerified=False, accepted=False, submitted=False)
    stable()
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False, retained=False)
    start = "confirm" in request
    h.check(request["confirm" if start else "audit"] == seal, "ROOM_CHANGED")
    root = h.lab.private(base / scope, start)
    folder, claim = root / seal, controls._claim(root, info)
    if start:
        h.check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        h.check(bind([], True) == snapshot, "ROOM_CHANGED")
        stable()
        # Capture writes at most 20 bounded PNGs plus one trial and its
        # manifests. Avoid consuming the single attempt on a known shortage.
        if os.path.lexists(base / "trials"):
            h.lab.private(base / "trials")
        disk = os.statvfs(base)
        h.check(disk.f_bavail * disk.f_frsize >=
                len(blob) + len(views) * _FRAMES * 9_000_000 + 1_048_576, "ROOM_PLAY_SPACE")
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        st = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        _record(folder, summary, files, request, views=views, run=run)
        h.check(os.path.samestat(st, h.lab.private(folder).stat()), "ROOM_CHANGED")
    h.check(h.regular(claim, 64) == seal.encode(), "ROOM_CHANGED")
    report, digest = _audit(folder, summary, raw, views=views)
    stable()
    result = dict(report, current=True, verified=True, readOnly=not start, retained=False)
    if report["status"] == "observed":
        result["trial"] = _retain(store, info, seal, digest, blob, create=start)
        stable()
        result["retained"] = True
    return result


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
