"""One local PNG observation per previously measured grid ZIP and controller release."""

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
from helmet import canonical, check, lab, regular, save, sha  # noqa: E402

VIEWS = ((1366, 768), (1920, 1080))
SCRIPT = "e87e550794322e574a1fda0c1549a3c70dae5a93d9113417a429016838eab8cb"
ERROR = re.compile(r"PRINT_[A-Z_]{1,40}")
MAX_IMAGE = 9 * 1024**2


def validate(spec):
    check(type(spec) is dict and set(spec) == {
        "previous", "sha256", "save", "cell", "count", "lines", "before", "after",
    })
    for field in ("previous", "sha256"):
        h.require_hash(spec[field])
    names = [spec[k] for k in ("save", "count", "lines")]
    check(all(type(s) is str and h.fit.SELECTOR.fullmatch(s) for s in names)
          and names[0].startswith("#") and len(set(names)) == 3)
    check(type(spec["cell"]) is int and 1 <= spec["cell"] <= 64)
    for field in ("before", "after"):
        row = spec[field]
        check(type(row) is list and len(row) == 2)
        for value in row:
            h.require_hash(value)
    check(spec["before"][0] != spec["after"][0] and spec["before"][1] == spec["after"][1])


def document(path, limit=16384):
    raw = regular(path, limit)
    value = json.loads(raw, object_pairs_hook=h.unique)
    check(type(value) is dict and canonical(value) == raw, "CHANGED")
    return value


def source(store, key, release, spec, binding):
    """Reproduce the previous package using today's controller and unchanged local inputs."""
    seal = spec["previous"]
    root = lab.private(lab.private(store / "helmet") / "runs")
    folder = lab.private(root / seal)
    info = document(folder / "manifest.json", 16_000_000)
    check(sha(canonical(info)) == seal and info["project"] == key and info["schema"] == 1
          and info["binding"] == binding and info["zip"] == spec["sha256"]
          and info["patches"] == [] and info["modules"] == {}, "CHANGED")
    req = info["request"]
    check(type(req) is dict and "fit" in req and "confirm" not in req, "PRINT_SOURCE")
    h.validate(req)
    # Supplementary gameplay evidence cannot authorize a print at different sizes.
    check({(p["width"], p["height"]) for p in req["plans"]} == set(VIEWS), "PRINT_SOURCE")
    fit = req["fit"]
    check({"mark", "exporting"} <= fit.get("accents", {}).keys()
          and spec["save"] in fit["buttons"]
          and spec["cell"] <= fit["rows"] * fit["columns"], "PRINT_SOURCE")
    history = h.audit(store, key, seal)
    check(history["status"] == "observed" and history["scope"] == "adaptation"
          and history["verified"] is True and history["accepted"] is False
          and history["sha256"] == spec["sha256"] and history["seal"] == seal
          and history["release"] == info["release"] and len(history["views"]) == 2, "PRINT_SOURCE")
    for plan, view in zip(req["plans"], history["views"], strict=True):
        check(plan.get("subdirectory") is True and view.get("subdirectory") is True
              and view["ok"] is True and view.get("textTransitions", 0) > 0
              and any(s["action"] == "click" for s in plan["steps"]), "PRINT_SOURCE")
    originals = h.inputs(store, req["source"])
    check(h.fingerprint(originals) == info["originals"], "CHANGED")
    blob = regular(folder / "game.zip", h.archive.MAX_ZIP)
    check(sha(blob) == spec["sha256"], "CHANGED")
    files = h.archive.verify_package(blob)
    check(h.fingerprint(files) == info["files"] and h.combine(originals, [], req) == files
          and h.archive.package(files) == blob, "CHANGED")
    scripts = [k for k in files if k.lower().endswith((".js", ".mjs"))]
    check(len(scripts) == 1 and scripts[0].lower().endswith(".js")
          and sha(files[scripts[0]]) == SCRIPT, "PRINT_LIBRARY")
    manifest = dict(schema=1, project=key, release=release, sourceRelease=info["release"],
                    spec=spec, binding=binding, bytes=len(blob), files=len(files))
    return manifest, files, fit


def claim_key(info):
    # Changing the cell, assertions or parent receipt cannot authorize a second visit.
    return sha(canonical([info["project"], info["spec"]["sha256"], info["release"]]))


def summary(info):
    return dict(status="preview", scope="print", seal=sha(canonical(info)),
                release=info["release"], sourceRelease=info["sourceRelease"],
                sha256=info["spec"]["sha256"], bytes=info["bytes"], files=info["files"],
                consumed=False, executed=False, accepted=False, submitted=False, modelCalls=0)


def measure(data, width, height):
    from helmet_print_pixels import evidence

    return evidence(data, width, height)


def finish(info, views):
    result = summary(info)
    check(type(views) is list and 1 <= len(views) <= len(VIEWS), "CHANGED")
    code = views[-1].get("code")
    check(code is not None or len(views) == len(VIEWS), "CHANGED")
    result.update(consumed=True, views=views)
    if code is not None:
        check(type(code) is str and ERROR.fullmatch(code), "CHANGED")
        result.update(status="blocked", code=code, executed=None)
    else:
        result.update(status="observed", executed=True)
    return result


def audit(store, key, release, seal, bind, guard):
    h.require_hash(seal)
    root = lab.private(lab.private(store / "helmet") / "prints")
    run = lab.private(root / seal)
    info = document(run / "manifest.json")
    check(sha(canonical(info)) == seal and info["project"] == key and info["schema"] == 1,
          "CHANGED")
    spec = info["spec"]
    validate(spec)
    claim = lab.private(root / "claims") / claim_key(info)
    check(regular(claim, 64) == seal.encode(), "CHANGED")
    done = claim.with_suffix(".done")
    if not os.path.lexists(done):
        guard()
        return dict(summary(info), status="blocked", code="INCOMPLETE", consumed=True,
                    executed=None, readOnly=True, current=False, verified=False)
    report = document(run / "report.json")
    views = report["views"]
    expected = finish(info, views)
    names = {"manifest.json", "report.json", "receipt.sha256"}
    for i, row in enumerate(views):
        view = dict(width=VIEWS[i][0], height=VIEWS[i][1])
        if "code" in row:
            check(i == len(views)-1
                  and canonical(row) == canonical(dict(viewport=view, code=row["code"])), "CHANGED")
            continue
        name = f"print-{i}.png"
        data = regular(run / name, MAX_IMAGE)
        sample = measure(data, row["width"], row["height"])
        check(canonical(row) == canonical(dict(viewport=view, **sample)), "CHANGED")
        names.add(name)
    check({p.name for p in run.iterdir()} == names
          and canonical(expected) == canonical(report)
          and regular(run / "receipt.sha256", 64) == sha(canonical(report)).encode()
          and regular(done, 64) == sha(canonical([seal, report])).encode(), "CHANGED")
    current = info["release"] == release
    guard()
    if current:
        check(bind(False) == {"binding": info["binding"], "patches": []}, "CHANGED")
        live, _, _ = source(store, key, release, spec, info["binding"])
        check(canonical(live) == canonical(info), "CHANGED")
    else:
        expected["status"] = "historical"
    guard()
    return dict(expected, current=current, readOnly=True, verified=True)


def handoff(store, key, release, req, bind, guard, observe=None):
    guard()
    check(type(req) is dict)
    if set(req) == {"audit"}:
        return audit(store, key, release, req["audit"], bind, guard)
    check(set(req) in ({"print"}, {"print", "confirm"}))
    spec = req["print"]
    validate(spec)
    snapshot = bind(False)
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    info, files, fit = source(store, key, release, spec, snapshot["binding"])
    report = summary(info)
    guard()
    if "confirm" not in req:
        return report
    seal = report["seal"]
    check(req["confirm"] == seal, "APPROVAL")
    root = store / "helmet" / "prints"
    claim = root / "claims" / claim_key(info)
    run = root / seal
    check(not os.path.lexists(claim) and not os.path.lexists(run), "ALREADY_STARTED")
    check(bind(True) == snapshot, "CHANGED")
    if observe is None:
        from helmet_print_probe import observe as run_probe

        observe = run_probe

    def recheck():
        guard()
        check(bind(False) == snapshot, "CHANGED")
        live, current, options = source(store, key, release, spec, snapshot["binding"])
        check(sha(canonical(live)) == seal and current == files and options == fit, "CHANGED")
        guard()

    recheck()
    lab.private(lab.private(root, True) / "claims", True)
    save(claim, seal.encode())
    run.mkdir(mode=0o700)
    identity = run.stat()
    save(run / "manifest.json", canonical(info))
    views = []
    for i, (width, height) in enumerate(VIEWS):
        # The postcheck of the first session is also the precheck for the next.
        check(os.path.samestat(lab.private(run).stat(), identity)
              and regular(claim, 64) == seal.encode(), "CHANGED")
        viewport = dict(width=width, height=height)
        try:
            png, pixel_width, pixel_height = observe(files, fit, spec, width, height)
            sample = measure(png, pixel_width, pixel_height)
        except Exception as exc:
            code = h.reason(exc)
            views.append(dict(viewport=viewport, code=code if ERROR.fullmatch(code)
                              else "PRINT_BROWSER"))
        else:
            check(os.path.samestat(lab.private(run).stat(), identity), "CHANGED")
            save(run / f"print-{i}.png", png)
            views.append(dict(viewport=viewport, **sample))
        recheck()
        if "code" in views[-1]:
            break
    check(os.path.samestat(lab.private(run).stat(), identity), "CHANGED")
    report = finish(info, views)
    save(run / "report.json", canonical(report))
    save(run / "receipt.sha256", sha(canonical(report)).encode())
    save(claim.with_suffix(".done"), sha(canonical([seal, report])).encode())
    return dict(audit(store, key, release, seal, bind, guard), readOnly=False)


def execute(key, release, req):
    with h.controller_session(key, release) as (store, guard, pipe):
        return handoff(store, key, release, req, lambda online: pipe([], online), guard)


if __name__ == "__main__":
    sys.exit(h.main(execute))
