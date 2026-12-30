"""Bind two real, isolated desktop room views to a locally retained scope proof."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_frame_store as frames  # noqa: E402
import helmet_room_view as view  # noqa: E402
import helmet_world_ready as world  # noqa: E402

h = view.h
check = h.check
LIMIT = 10_600_000
FIELDS = view.scope._FIELDS | {"scopeProof", "decoder"}


def _row(size, sample, picture, *, legacy=False):
    w, height = size
    if picture is None:
        check(type(sample) is str and re.fullmatch("ROOM_[A-Z_]{1,40}", sample), "ROOM_RESULT")
        return dict(width=w, height=height, code=sample)
    view.validate(sample, size, legacy=legacy)
    check(legacy or sample["alphaMaterials"] == 1, "ROOM_ALPHA")
    return dict(width=w, height=height, sample=sample, released=True, frame=view.frame(picture, size))


def _report(summary, rows):
    ok = all("sample" in row for row in rows)
    return h.canonical(dict(summary, views=rows, status="observed" if ok else "blocked"))


def _audit(folder, summary, raw):
    h.lab.private(folder)
    members = {"manifest.json", "report.json", "receipt.sha256"}
    check(h.regular(folder/"manifest.json", 4096) == raw, "ROOM_CHANGED")
    manifest = json.loads(raw, object_pairs_hook=h.unique)
    check(type(manifest.get("schema")) is int and manifest["schema"] in (1, 2)
          and h.sha(raw) == summary["seal"], "ROOM_CHANGED")
    legacy = manifest["schema"] == 1
    data = h.regular(folder/"report.json", 8192)
    check(h.regular(folder/"receipt.sha256", 64) == h.sha(data).encode(), "ROOM_CHANGED")
    obj = json.loads(data, object_pairs_hook=h.unique)
    rows = []
    for size, row in zip(view.VIEWS, obj["views"], strict=True):
        if "frame" in row:
            leaf = str(size[0])+".png"
            members.add(leaf)
            rows.append(_row(size, row["sample"], h.regular(folder/leaf, 9_000_000), legacy=legacy))
        else:
            rows.append(_row(size, row["code"], None))
    check(_report(summary, rows) == data and {f.name for f in folder.iterdir()} == members,
          "ROOM_CHANGED")
    return obj


def _record(folder, assets, summary, raw):
    h.save(folder/"manifest.json", raw)
    try:
        results = asyncio.run(view.run(*assets))
    except Exception:
        results = [("ROOM_BROWSER", None)]*len(view.VIEWS)
    rows = []
    with frames.FrameStore(folder, h.save) as output:
        for size, (sample, picture) in zip(view.VIEWS, results, strict=True):
            # Generic synthetic views may omit the layer. The real room must
            # draw it. Keep a terminal record if it never requested the map.
            if picture is not None and sample["alphaMaterials"] == 0:
                sample, picture = "ROOM_ALPHA", None
            rows.append(_row(size, sample, picture))
            if picture is not None:
                output.write(folder/(str(size[0])+".png"), picture)
    data = _report(summary, rows)
    h.save(folder/"report.json", data)
    h.save(folder/"receipt.sha256", h.sha(data).encode())


def handoff(store, key, release, request, guard, bind):
    guard()
    check(type(request) is dict and set(request) in
          (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "ROOM_INPUT")
    base = h.lab.private(store/"helmet")
    pin = base/"original-scope.sha256"
    anchor = h.regular(pin, 64)
    snapshot = bind([], False)
    h.require_hash(snapshot["binding"])
    check(snapshot["patches"] == [], "BINDING")

    def stable():
        guard()
        check(bind([], False) == snapshot and h.regular(pin, 64) == anchor, "ROOM_CHANGED")

    payload = {k: request[k] for k in FIELDS}
    assets = view.assemble(payload, anchor)
    digests = view.fingerprints(*assets)
    info = dict(project=key, release=release, scope="room-display", schema=2,
                identity=snapshot["binding"], original=anchor.decode(),
                source=h.sha(h.canonical(payload)), files=digests, views=view.VIEWS)
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(seal=seal, release=release, scope=info["scope"], privateOnly=True,
                   files=digests, modelCalls=0, accepted=False, submitted=False)
    stable()
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    check(request["confirm" if start else "audit"] == seal, "ROOM_CHANGED")
    root = h.lab.private(base/"rooms", start)
    folder = root/seal
    claim = root/(h.sha(h.canonical([key, release, info["original"]]))+".claim")
    if start:
        check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        check(bind([], True) == snapshot, "ROOM_CHANGED")
        stable()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        st = h.lab.private(folder).stat()
        _record(folder, assets, summary, raw)
        check(os.path.samestat(st, h.lab.private(folder).stat()), "ROOM_CHANGED")
    check(h.regular(claim, 64) == seal.encode(), "ROOM_CHANGED")
    report = _audit(folder, summary, raw)
    stable()
    return dict(report, current=True, verified=True, readOnly=not start)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(LIMIT+1)
        check(len(raw) <= LIMIT, "LIMIT")
        request = json.loads(raw.decode(), object_pairs_hook=h.unique)
        result = world._session(args.project, args.release, request, handoff)
        print(h.canonical(result).decode())
        return 2 if result["status"] == "blocked" else 0
    except Exception as exc:
        print(json.dumps(dict(status="blocked", code=h.reason(exc), accepted=False,
                              submitted=False, modelCalls=0)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
