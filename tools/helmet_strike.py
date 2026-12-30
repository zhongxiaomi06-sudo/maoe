"""One trusted click and two private frames derived from an audited terrain edit."""

import asyncio
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_excavate as excavate  # noqa: E402
import helmet_frame_store as frames  # noqa: E402
import helmet_landscape_probe as landscape  # noqa: E402
import helmet_strike_probe as strike  # noqa: E402

h, terrain = excavate.h, excavate.terrain
check = h.check
FIELDS = excavate.FIELDS | {"editRelease", "editSeal"}
LIMIT = 9_005_120
_NAMES = ("before.png", "after.png")


def _audit(folder, summary, manifest, phase):
    h.lab.private(folder)
    names = {"manifest.json", "report.json", "receipt.sha256"}
    check(h.regular(folder / "manifest.json", 4096) == manifest, "CHANGED")
    data = h.regular(folder / "report.json", 4096)
    check(h.regular(folder / "receipt.sha256", 64) == h.sha(data).encode(), "CHANGED")
    report = json.loads(data, object_pairs_hook=h.unique)
    check(type(report) is dict, "CHANGED")
    sample = report.get("sample", {"blocked": report.get("code")})
    checked = terrain._result(summary, sample, phase)
    check(h.canonical(checked) == data, "CHANGED")
    if checked["status"] == "observed":
        names.update(_NAMES)
        strike.verify_pictures(sample, tuple(h.regular(folder / n, 9_000_000) for n in _NAMES))
    check({p.name for p in folder.iterdir()} == names, "CHANGED")
    return checked


def _record(folder, summary, assets, observer, phase, stable):
    stamp = h.lab.private(folder).stat()
    scripts, roles, point = assets
    try:
        sample = asyncio.run(terrain.probe.run(scripts, summary["files"], roles, point,
                                               observer, ground=phase))
        # Verify both compositor images against the world sample before saving either.
        strike.verify_pictures(sample, phase.pictures)
    except Exception as exc:
        code = h.reason(exc)
        sample = {"blocked": code if code in phase.CODES else "TERRAIN_BROWSER"}
    stable()
    check(os.path.samestat(h.lab.private(folder).stat(), stamp), "CHANGED")
    result = terrain._result(summary, sample, phase)
    if result["status"] == "observed":
        with frames.FrameStore(folder) as output:
            for name, data in zip(_NAMES, phase.pictures, strict=True):
                output.write(folder / name, data)
    raw = h.canonical(result)
    h.save(folder / "report.json", raw)
    h.save(folder / "receipt.sha256", h.sha(raw).encode())


def handoff(store, key, release, request, guard, bind):
    guard()
    check(type(request) is dict and set(request) in
          (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "SCOPE")
    for field in {"editSeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[field])
    older = request["editRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])

    def stable():
        guard()
        check(bind([], False) == snapshot, "CHANGED")

    # Rebuild only the exact previous observation. No new operation reaches it.
    old = {k: request[k] for k in excavate.FIELDS}
    old["audit"] = request["editSeal"]
    prior, scripts, roles, point, previous = excavate._handoff(
        store, key, older, old, guard, bind, rebuild=True)
    check(prior["status"] == "observed" and prior["scope"] == "terrain-edit" and
          prior["current"] is prior["verified"] is prior["readOnly"] is True and
          prior["release"] == older and prior["seal"] == old["audit"] and
          set(scripts) == {"host", "mesh", "detail"} and h.fingerprint(scripts) == prior["files"],
          "STRIKE_HISTORY")
    stable()
    linked = landscape.link(scripts)
    files = h.fingerprint(linked)
    check(set(files) == {"host", "mesh", "detail"} and len(set(files.values())) == 3 and
          {k for k in files if files[k] != prior["files"][k]} == {"host"}, "STRIKE_API")
    phase = strike.Phase(previous)
    observer = phase.observer_digest()
    h.require_hash(observer)
    check(observer != previous.observer_digest(), "STRIKE_OBSERVER")
    info = dict(schema=1, project=key, release=release, scope="terrain-strike",
                identity=snapshot["binding"], source=h.sha(h.canonical(request["height"])),
                editRelease=older, editSeal=prior["seal"], heightProof=request["proof"],
                bindings=h.sha(h.canonical(request["bindings"])), files=files,
                observer=observer, view=strike.SIZE)
    manifest = h.canonical(info)
    seal = h.sha(manifest)
    summary = dict(seal=seal, release=release, scope=info["scope"], privateOnly=True,
                   modelCalls=0, accepted=False, submitted=False, files=files)
    stable()
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    check(request["confirm" if start else "audit"] == seal, "CHANGED")
    source = request["height"]["host"]["hostSha256"]
    h.require_hash(source)
    root = h.lab.private(h.lab.private(store / "helmet") / "terrain-strikes", start)
    folder = root / seal
    claim = root / (h.sha(h.canonical([key, release, source])) + ".claim")
    if start:
        check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        check(bind([], True) == snapshot, "CHANGED")
        stable()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        stamp = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", manifest)
        _record(folder, summary, (linked, roles, point), observer, phase, stable)
        check(os.path.samestat(h.lab.private(folder).stat(), stamp), "CHANGED")
    check(h.regular(claim, 64) == seal.encode(), "CHANGED")
    checked = _audit(folder, summary, manifest, phase)
    stable()
    return dict(checked, current=True, verified=True, readOnly=not start)


def main():
    return terrain.main(handoff, limit=LIMIT)


if __name__ == "__main__":
    sys.exit(main())
