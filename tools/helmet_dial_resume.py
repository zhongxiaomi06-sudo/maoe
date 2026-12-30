"""Private thermal-dial ledger shared by the fixed resize and focus-loss experiments."""

import asyncio
import json
import os
import re
import sys
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_atlas_png as png  # noqa: E402
import helmet_dial_resume_driver as driver  # noqa: E402
import helmet_sources as sources  # noqa: E402
import helmet_trial as trial  # noqa: E402
from helmet_frame_store import FrameStore  # noqa: E402

check = h.check
_SCOPE = "dial-resume"
_FRAME = 9_000_000
_LIMIT = 12


@dataclass(frozen=True)
class Experiment:
    """An entry point binds the entire route. These are never request fields."""
    scope: str
    folder: str
    prefix: str
    observer: ModuleType

    def valid(self, code):
        return type(code) is str and re.fullmatch(self.prefix + "_[A-Z_]{1,36}", code)


_RESIZE = Experiment(_SCOPE, "dial-resumes", "RESUME", driver)


def _source(store, key, release, previous, digest, binding):
    """Recover the original input and check it against today's complete static rebuild."""
    h.require_hash(previous)
    h.require_hash(digest)
    root = h.lab.private(h.lab.private(store / "helmet") / "runs")
    folder = h.lab.private(root / previous)
    info = sources._record(folder, key, previous)
    check(info["binding"] == binding and info["zip"] == digest, "RESUME_SOURCE")
    trial._history(info["release"], release)
    req = info["request"]
    check(set(req) == {"source", "factory", "modules", "surface", "plans"} and
          {"thermal", "nudge"} <= req["surface"].keys() and
          (req["surface"]["width"], req["surface"]["height"]) == (390, 844),
          "RESUME_SOURCE")
    modules, factory, plans = req["modules"], req["factory"], req["plans"]
    check("plane" in modules and set(info["modules"]) == {modules["entry"], modules["scene"]}
          and info["modules"][modules["scene"]] == modules["plane"]["sceneSha256"]
          and len(factory["notices"]) == 2
          and info["originals"] == {"maoe-factory.js": factory["sha256"], **factory["notices"]}
          and set(info["files"]) == {*info["originals"], "index.html", "maoe-core.js",
                                     "maoe-surface.js"}, "RESUME_SOURCE")
    driver.validate(plans)
    history = h.audit(store, key, previous, current_release=release)
    check(history["scope"] == "surface" and history["status"] == "observed" and
          history["verified"] is history["readOnly"] is history["executed"] is True
          and history["accepted"] is history["submitted"] is False
          and history["seal"] == previous and history["release"] == info["release"]
          and history["sha256"] == digest and history["files"] == 6
          and len(history["views"]) == len(plans) == len(driver.SIZES), "RESUME_HISTORY")
    for size, plan, view in zip(driver.SIZES, plans, history["views"], strict=True):
        check((plan["width"], plan["height"]) == size and plan.get("subdirectory") is True
              and len(plan["steps"]) == 8 and plan["steps"][6].get("thermalTarget") == 68
              and view.get("subdirectory") is view["ok"] is True
              and view["surface"]["hits"] == view["surface"]["presses"] == 1
              and view["surface"]["rounds"] == 1 and view["frames"] == 9
              and view["steps"][6]["readoutWait"]["thermalMatched"] is True,
              "RESUME_ROUTE")
    original = h.inputs(store, req["source"])
    check(h.fingerprint(original) == info["originals"], "RESUME_ORIGINAL")
    pins, core = h.compile_modules(store, req, original)
    check(pins == info["modules"], "RESUME_MODULES")
    blob = h.regular(folder / "game.zip", h.archive.MAX_ZIP)
    check(h.sha(blob) == digest and len(blob) == history["bytes"], "RESUME_ZIP")
    files = h.archive.verify_package(blob)
    check(h.fingerprint(files) == info["files"] and h.combine(original, [], req, core) == files
          and h.archive.package(files) == blob, "RESUME_REBUILD")
    manifest = dict(schema=1, project=key, scope=_SCOPE, release=release, binding=binding,
                    sourceRelease=info["release"], previous=previous, zip=digest, bytes=len(blob),
                    files=info["files"], plans=h.sha(h.canonical(plans)), views=driver.SIZES,
                    observation=h.sha(h.canonical(history)))
    return manifest, files, plans


def _encode(size, index, data, experiment):
    expected = experiment.observer.frame_size(size, index)
    try:
        check(type(data) is bytes and 50 < len(data) <= _FRAME and data[25] in (2, 6)
              and png._dimensions(data, data[25] == 2, expected[0]*expected[1]) == list(expected),
              "RESUME_PNG")
    except Exception:
        raise ValueError("RESUME_PNG") from None
    return h.sha(data)


def _row(size, state, experiment, plan):
    fields = {"stage", "samples", "pictures"}
    check(type(state) is dict and set(state) in (fields, fields | {"code"})
          and type(state["pictures"]) is list and len(state["pictures"]) <= _LIMIT
          and type(state["samples"]) is list and all(type(s) is dict for s in state["samples"]),
          "RESUME_RECORD")
    if "code" in state:
        check(experiment.valid(state["code"]), "RESUME_RECORD")
    experiment.observer.check_state(size, state, plan=plan)
    frames = [_encode(size, i, image, experiment) for i, image in enumerate(state["pictures"])]
    return dict(width=size[0], height=size[1], frames=frames,
                **{k: v for k, v in state.items() if k != "pictures"})


def _failed(exc, fallback, experiment):
    code = h.reason(exc).replace("RESUME_", experiment.prefix + "_", 1)
    return dict(stage="SETUP", pictures=[], samples=[],
                code=code if experiment.valid(code) else experiment.prefix + fallback)


def _report(summary, rows):
    status = "blocked" if any("code" in row for row in rows) else "observed"
    return h.canonical(dict(summary, status=status, views=rows, consumed=True))


def _record(folder, summary, files, plans, experiment):
    try:
        states = asyncio.run(experiment.observer.run(files.copy(), deepcopy(plans)))
        check(type(states) is list and len(states) == len(driver.SIZES), "RESUME_BROWSER")
    except Exception as exc:
        states = [_failed(exc, "_BROWSER", experiment) for _ in driver.SIZES]
    rows = []
    with FrameStore(folder) as output:
        for size, state, plan in zip(driver.SIZES, states, plans, strict=True):
            try:
                row = _row(size, state, experiment, plan)
            except Exception as exc:
                state = _failed(exc, "_RECORD", experiment)
                row = _row(size, state, experiment, plan)
            for i, image in enumerate(state["pictures"]):
                output.write(folder / f"{size[0]}-{i}.png", image)
            rows.append(row)
    data = _report(summary, rows)
    h.save(folder / "report.json", data)
    h.save(folder / "receipt.sha256", h.sha(data).encode())


def _audit(folder, raw, summary, experiment, plans):
    h.lab.private(folder)
    check(h.regular(folder / "manifest.json", 65536) == raw, "RESUME_MANIFEST")
    data = h.regular(folder / "report.json", 131072)
    digest = h.sha(data)
    check(h.regular(folder / "receipt.sha256", 64) == digest.encode(), "RESUME_RECEIPT")
    report = json.loads(data, object_pairs_hook=h.unique)
    check(type(report) is dict and type(report.get("views")) is list and
          len(report["views"]) == len(driver.SIZES), "RESUME_RECEIPT")
    names = {"manifest.json", "report.json", "receipt.sha256"}
    rows = []
    for size, row, plan in zip(driver.SIZES, report["views"], plans, strict=True):
        check(type(row) is dict and type(row.get("frames")) is list
              and len(row["frames"]) <= _LIMIT, "RESUME_RECEIPT")
        paths = [f"{size[0]}-{i}.png" for i in range(len(row["frames"]))]
        names.update(paths)
        state = {k: v for k, v in row.items() if k not in {"width", "height", "frames"}}
        state["pictures"] = [h.regular(folder / name, _FRAME) for name in paths]
        rows.append(_row(size, state, experiment, plan))
    check(data == _report(summary, rows) and names == {p.name for p in folder.iterdir()},
          "RESUME_RECEIPT")
    return report, digest


def handoff(store, key, release, req, guard, pipe):
    return observe(store, key, release, req, guard, pipe, _RESIZE)


def observe(store, key, release, req, guard, pipe, experiment):
    guard()
    fields = {"previous", "sha256"}
    check(type(req) is dict and set(req) in (fields, fields | {"confirm"}, {"audit"}),
          "RESUME_REQUEST")
    for value in req.values():
        h.require_hash(value)
    snapshot = pipe([], False)
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "RESUME_BINDING")
    binding = snapshot["binding"]
    h.require_hash(binding)
    start = "confirm" in req
    current = True
    if "audit" in req:
        root = h.lab.private(h.lab.private(store / "helmet") / experiment.folder)
        folder = h.lab.private(root / req["audit"])
        raw = h.regular(folder / "manifest.json", 65536)
        saved = json.loads(raw, object_pairs_hook=h.unique)
        check(type(saved) is dict and h.sha(raw) == req["audit"] and h.canonical(saved) == raw
              and saved["project"] == key and saved["binding"] == binding
              and saved["scope"] == experiment.scope, "RESUME_MANIFEST")
        previous, digest = saved["previous"], saved["zip"]
        current = saved["release"] == release
        if not current:
            trial._history(saved["release"], release)
        release = saved["release"]
    else:
        previous, digest = req["previous"], req["sha256"]

    def stable():
        guard()
        check(pipe([], False) == snapshot, "RESUME_BINDING")

    def prepare():
        source, files, plans = _source(store, key, release, previous, digest, binding)
        stable()
        return dict(source, scope=experiment.scope), files, plans

    info, files, plans = prepare()
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(scope=experiment.scope, release=release, seal=seal, previous=previous,
                   sourceRelease=info["sourceRelease"], sha256=digest, bytes=info["bytes"],
                   files=len(files), accepted=False, submitted=False, rightsVerified=False,
                   privateOnly=True, modelCalls=0)
    if not start and "audit" not in req:
        return dict(summary, status="preview", executed=False, consumed=False)
    check(req["confirm" if start else "audit"] == seal, "RESUME_CHANGED")
    root = h.lab.private(h.lab.private(store / "helmet") / experiment.folder, start)
    folder = root / seal
    # All receipts for the same archive and release share the same one-shot claim.
    claim = root / (h.sha(h.canonical([key, release, digest])) + ".claim")
    done = claim.with_suffix(".done")
    if start:
        check(not any(os.path.lexists(p) for p in (claim, done, folder)), "ALREADY_STARTED")
        disk = os.statvfs(root)
        check(disk.f_bavail * disk.f_frsize >= _LIMIT * len(driver.SIZES) * _FRAME + 1048576,
              "RESUME_SPACE")
        check(pipe([], True) == snapshot, "RESUME_BINDING")
        stable()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        ident = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        _record(folder, summary, files, plans, experiment)
        check(os.path.samestat(h.lab.private(folder).stat(), ident), "RESUME_CHANGED")
    check(h.regular(claim, 64) == seal.encode(), "RESUME_CLAIM")
    if not start and not os.path.lexists(done):
        stable()
        return dict(summary, status="blocked", code="INCOMPLETE", consumed=True, executed=False,
                    readOnly=True, verified=False, current=False)
    result, receipt = _audit(folder, raw, summary, experiment, plans)
    if start:
        check(prepare() == (info, files, plans), "RESUME_CHANGED")
    stable()
    marker = h.sha(h.canonical([seal, receipt])).encode()
    if start:
        h.save(done, marker)
    check(h.regular(done, 64) == marker, "RESUME_DONE")
    public = [dict(row, frames=len(row["frames"]), samples=len(row["samples"]))
              for row in result["views"]]
    return dict(result, status=result["status"] if current else "historical", views=public,
                readOnly=not start, current=current, verified=True, executed=start, receipt=receipt)


def execute(key, release, req):
    with h.controller_session(key, release) as (store, guard, pipe):
        return handoff(store, key, release, req, guard, pipe)


if __name__ == "__main__":
    sys.exit(h.main(execute))
