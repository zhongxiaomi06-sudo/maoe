"""Reconcile the retained illustrated page and play its historical routes offline."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_atlas_png as png  # noqa: E402
import helmet_clock_driver as driver  # noqa: E402
import helmet_clock_origin as origin  # noqa: E402
import helmet_clock_parent as parent  # noqa: E402
from helmet_frame_store import FrameStore  # noqa: E402

check = h.check
_SCOPE = "illustrated-clock"
_LIMIT = 32 * 1024**2
_FRAME = 9_000_000


def _prepare(store, key, release, incoming, guard, pipe):
    guard()
    fields = {"trial", "request", "mode"}
    check(type(incoming) is dict and set(incoming) in
          (fields, fields | {"confirm"}, fields | {"audit"}), "CLOCK_REQUEST")
    for name in ("trial", "audit", "confirm"):
        if name in incoming:
            h.require_hash(incoming[name])
    mode = incoming["mode"]
    check(mode in ("controlled", "realtime"), "CLOCK_MODE")
    snapshot = pipe([], False)
    check(snapshot["patches"] == [], "CLOCK_BINDING")
    binding = snapshot["binding"]
    h.require_hash(binding)
    req = incoming["request"]
    files, meta = origin.verify(store, key, release, binding, incoming["trial"], req)
    courses = parent.routes(store, key, binding, req["original"])
    rows = driver.sequence(courses, mode)
    inputs = [driver.timings(course) for course in rows]
    info = dict(schema=1, project=key, scope=_SCOPE, release=release, binding=binding, mode=mode,
                trial=incoming["trial"], observation=meta["observation"], source=meta["seal"],
                files=meta["files"], zip=meta["zip"], bytes=meta["bytes"],
                request=h.sha(h.canonical(req)), routes=h.sha(h.canonical(courses)),
                timings=h.sha(h.canonical(inputs)), views=driver.SIZES)
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(scope=_SCOPE, release=release, seal=seal, trial=info["trial"], mode=mode,
                   sha256=info["zip"], bytes=info["bytes"], files=len(files), levels=len(rows),
                   keys=sum(map(len, inputs)), inputProof=info["timings"],
                   accepted=False, rightsVerified=False, submitted=False, privateOnly=True,
                   modelCalls=0)
    guard()
    check(pipe([], False) == snapshot, "CLOCK_BINDING")
    return snapshot, summary, raw, files, courses


def _encode(size, image):
    check(type(image) is bytes and 50 < len(image) <= _FRAME and image[25] in (2, 6)
          and png._dimensions(image, image[25] == 2, size[0]*size[1]) == list(size), "CLOCK_PNG")
    return h.sha(image)


def _row(size, state, courses, mode):
    fields = {"stage", "pictures", "logs", "level", "index", "verified", "latest"}
    check(type(state) is dict and set(state) in (fields, fields | {"code"}), "CLOCK_RECORD")
    fixed = mode == "controlled"
    rows = driver.sequence(courses, mode)
    groups = state["logs"]
    images = state["pictures"]
    check(type(groups) is list and len(groups) <= len(rows)
          and type(images) is list and len(images) <= (17 if fixed else 1), "CLOCK_RECORD")
    for i, (course, log) in enumerate(zip(rows, groups)):
        check(type(log) is list and log, "CLOCK_RECORD")
        expected = driver.timings(course)
        if "code" in state and i == len(groups)-1:
            check(len(log) <= len(expected), "CLOCK_RECORD")
            if len(log) < len(expected):
                check(state["level"] == course["level"] and state["index"] >= len(log),
                      "CLOCK_RECORD")
                expected = expected[:len(log)]
        driver._keys(expected, log, fixed)
    level, n, count = (state[k] for k in ("level", "index", "verified"))
    latest = state["latest"]
    check(all(type(k) is int for k in (level, n, count)) and 0 <= level <= 8 and
          0 <= n <= (len(courses[level-1]["releases"]) if level else 0) and
          sum(map(len, groups)) == count <= sum(len(r["releases"]) for r in rows)
          and type(latest) is list and len(latest) in (0, 3)
          and all(type(k) is int and 0 <= k <= 600000 for k in latest)
          and state["stage"] in driver.STAGES, "CLOCK_RECORD")
    frames = [_encode(size, img) for img in images]
    row = dict(width=size[0], height=size[1], frames=frames, logs=groups,
               stage=state["stage"], index=n, level=level, verified=count, latest=latest)
    if "code" in state:
        code = state["code"]
        check(type(code) is str and re.fullmatch("CLOCK_[A-Z_]{1,32}", code), "CLOCK_RECORD")
        return dict(row, code=code)
    check(len(groups) == len(rows) and latest == groups[-1][-1] and state["stage"] == "CLOSE",
          "CLOCK_INCOMPLETE")
    check((level, n) == ((1, 0) if fixed else (2, len(groups[0]))) and
          len(frames) == len(set(frames)) == (17 if fixed else 1), "CLOCK_FRAMES")
    return dict(row, completed=len(groups), replay=fixed, clicks=9 if fixed else 1,
                trustedKeys=2*count)


def _failed(code):
    return dict(stage="SETUP", pictures=[], logs=[], level=0, index=0, verified=0,
                latest=[], code=code)


def _report(summary, rows):
    outcome = "blocked" if any("code" in r for r in rows) else "observed"
    return h.canonical(dict(summary, views=rows, status=outcome))


def _name(size, i):
    return f"{size[0]}-{i}.png"


def _record(folder, summary, files, courses):
    mode = summary["mode"]
    try:
        states = asyncio.run(driver.run(files.copy(), courses, mode))
        check(type(states) is list and len(states) == len(driver.SIZES), "CLOCK_BROWSER")
    except Exception:
        states = [_failed("CLOCK_BROWSER") for _ in driver.SIZES]
    rows = []
    with FrameStore(folder) as output:
        for size, state in zip(driver.SIZES, states, strict=True):
            try:
                row = _row(size, state, courses, mode)
            except Exception as exc:
                code = h.reason(exc)
                state = _failed(code if code.startswith("CLOCK_") else "CLOCK_RECORD")
                row = _row(size, state, courses, mode)
            for i, image in enumerate(state["pictures"]):
                output.write(folder / _name(size, i), image)
            rows.append(row)
    data = _report(summary, rows)
    h.save(folder / "report.json", data)
    h.save(folder / "receipt.sha256", h.sha(data).encode())


def _audit(folder, raw, summary, courses):
    h.lab.private(folder)
    check(h.regular(folder / "manifest.json", 65536) == raw, "CLOCK_MANIFEST")
    data = h.regular(folder / "report.json", 131072)
    digest = h.sha(data)
    check(h.regular(folder / "receipt.sha256", 64) == digest.encode(), "CLOCK_RECEIPT")
    result = json.loads(data, object_pairs_hook=h.unique)
    members = {"manifest.json", "report.json", "receipt.sha256"}
    check(type(result) is dict and type(result.get("views")) is list
          and len(result["views"]) == len(driver.SIZES), "CLOCK_RECEIPT")
    rows = []
    for size, entry in zip(driver.SIZES, result["views"], strict=True):
        check(type(entry) is dict and type(entry.get("frames")) is list and
              len(entry["frames"]) <= 17, "CLOCK_RECEIPT")
        names = [_name(size, i) for i in range(len(entry["frames"]))]
        members.update(names)
        state = {k: entry[k] for k in ("stage", "logs", "level", "index", "verified", "latest")}
        state["pictures"] = [h.regular(folder / name, _FRAME) for name in names]
        if "code" in entry:
            state["code"] = entry["code"]
        rows.append(_row(size, state, courses, summary["mode"]))
    check(data == _report(summary, rows) and members == {p.name for p in folder.iterdir()},
          "CLOCK_RECEIPT")
    return result, digest


def handoff(store, key, release, incoming, guard, pipe):
    snapshot, summary, raw, files, courses = _prepare(store, key, release, incoming, guard, pipe)
    seal = summary["seal"]
    if not ("confirm" in incoming or "audit" in incoming):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in incoming
    check(incoming["confirm" if start else "audit"] == seal, "CLOCK_CHANGED")
    root = h.lab.private(h.lab.private(store / "helmet") / _SCOPE, start)
    # No operation list, field alias or altered proof can buy another attempt.
    claim = root / (h.sha(h.canonical([key, release, summary["sha256"], summary["mode"]])) + ".claim")
    folder = root / seal
    done = claim.with_suffix(".done")
    if start:
        check(not os.path.lexists(folder) and not os.path.lexists(claim) and
              not os.path.lexists(done), "ALREADY_STARTED")
        check(pipe([], True) == snapshot and pipe([], False) == snapshot, "CLOCK_BINDING")
        guard()
        disk = os.statvfs(root)
        check(disk.f_bavail * disk.f_frsize >= (34 if summary["mode"] == "controlled" else 2)
              * _FRAME + 1048576, "CLOCK_SPACE")
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        ident = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        _record(folder, summary, files, courses)
        check(os.path.samestat(ident, h.lab.private(folder).stat()), "CLOCK_CHANGED")
    check(h.regular(claim, 64) == seal.encode(), "CLOCK_CLAIM")
    result, digest = _audit(folder, raw, summary, courses)
    again = _prepare(store, key, release, incoming, guard, pipe)
    check(again[0] == snapshot and again[2] == raw and again[3] == files and again[4] == courses,
          "CLOCK_CHANGED")
    guard()
    marker = h.sha(h.canonical([seal, digest])).encode()
    if start:
        h.save(done, marker)
    check(h.regular(done, 64) == marker, "CLOCK_DONE")
    # Detailed timing samples stay in the private report, keyed by the seal.
    public = [{k: v for k, v in r.items() if k not in {"frames", "logs", "latest"}} |
              {"frames": len(r["frames"])} for r in result["views"]]
    return dict(result, views=public, receipt=digest, readOnly=not start,
                current=True, verified=True, executed=start)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(_LIMIT+1)
        check(len(raw) <= _LIMIT, "LIMIT")
        request = json.loads(raw.decode(), object_pairs_hook=h.unique)
        with h.controller_session(args.project, args.release) as (store, guard, pipe):
            result = handoff(store, args.project, args.release, request, guard, pipe)
    except Exception as exc:
        result = dict(status="blocked", code=h.reason(exc), modelCalls=0,
                      accepted=False, submitted=False, privateOnly=True, rightsVerified=False)
    print(h.canonical(result).decode())
    return 2 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    sys.exit(main())
