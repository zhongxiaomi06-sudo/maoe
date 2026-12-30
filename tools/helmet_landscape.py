"""A separate private two-view receipt for one audited density observation."""

import asyncio
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density as density  # noqa: E402
import helmet_frame_store as frames  # noqa: E402
import helmet_landscape_probe as landscape  # noqa: E402

h, terrain = density.h, density.terrain
FIELDS = density.FIELDS | {"densityRelease", "densitySeal"}
_NAMES = tuple(str(size[0]) + ".png" for size in landscape.VIEWS)


def _pictures(sample, pictures):
    h.check(type(pictures) is tuple and len(pictures) == len(landscape.VIEWS), "LANDSCAPE_IMAGE")
    for size, row, image in zip(landscape.VIEWS, sample["frames"], pictures, strict=True):
        h.check(landscape.frame(image, size) == row["sha256"], "LANDSCAPE_IMAGE")


def _audit(folder, summary, raw, phase):
    h.lab.private(folder)
    names = {"manifest.json", "report.json", "receipt.sha256"}
    h.check(h.regular(folder / "manifest.json", 4096) == raw, "CHANGED")
    record = h.regular(folder / "report.json", 4096)
    h.check(h.regular(folder / "receipt.sha256", 64) == h.sha(record).encode(), "CHANGED")
    report = json.loads(record, object_pairs_hook=h.unique)
    h.check(type(report) is dict, "CHANGED")
    observed = report.get("sample", {"blocked": report.get("code")})
    checked = terrain._result(summary, observed, phase)
    h.check(h.canonical(checked) == record, "CHANGED")
    if checked["status"] == "observed":
        names.update(_NAMES)
        _pictures(observed, tuple(h.regular(folder / name, 9_000_000) for name in _NAMES))
    h.check({p.name for p in folder.iterdir()} == names, "CHANGED")
    return checked


def _ledger(store, request, guard, bind, snapshot, info, scripts, roles, point, phase):
    key, release, digests = info["project"], info["release"], info["files"]
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(seal=seal, release=release, scope=info["scope"], privateOnly=True,
                   modelCalls=0, accepted=False, submitted=False, files=digests)
    guard()
    h.check(bind([], False) == snapshot, "CHANGED")
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    h.check(request["confirm" if start else "audit"] == seal, "CHANGED")
    source_digest = request["height"]["host"]["hostSha256"]
    h.require_hash(source_digest)
    root = h.lab.private(h.lab.private(store / "helmet") / "landscapes", start)
    folder = root / seal
    claim = root / (h.sha(h.canonical([key, release, source_digest])) + ".claim")
    if start:
        h.check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        h.check(bind([], True) == snapshot and bind([], False) == snapshot, "CHANGED")
        guard()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        st = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        try:
            observed = asyncio.run(terrain.probe.run(scripts, digests, roles, point,
                                                     info["observer"], ground=phase))
            phase.validate(observed)
            # Check the entire pair before allowing either image onto disk.
            _pictures(observed, phase.pictures)
        except Exception as exc:
            code = h.reason(exc)
            observed = {"blocked": code if code in phase.CODES else "TERRAIN_BROWSER"}
        guard()
        h.check(os.path.samestat(h.lab.private(folder).stat(), st) and
                bind([], False) == snapshot, "CHANGED")
        result = terrain._result(summary, observed, phase)
        if result["status"] == "observed":
            with frames.FrameStore(folder) as output:
                for name, image in zip(_NAMES, phase.pictures, strict=True):
                    output.write(folder / name, image)
        report = h.canonical(result)
        h.save(folder / "report.json", report)
        h.save(folder / "receipt.sha256", h.sha(report).encode())
    h.check(h.regular(claim, 64) == seal.encode(), "CHANGED")
    checked = _audit(folder, summary, raw, phase)
    h.check(bind([], False) == snapshot, "CHANGED")
    guard()
    return dict(checked, current=True, verified=True, readOnly=not start)


def handoff(store, key, release, request, guard, bind):
    guard()
    h.check(type(request) is dict and set(request) in
            (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "SCOPE")
    for field in {"densitySeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[field])
    older = request["densityRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    h.check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    old = {k: request[k] for k in density.FIELDS}
    old["audit"] = request["densitySeal"]
    prior, scripts, roles, point, previous = density._handoff(
        store, key, older, old, guard, bind, rebuild=True)
    h.check(prior["status"] == "observed" and prior["scope"] == "density-contact" and
            prior["readOnly"] is prior["verified"] is True and prior["seal"] == old["audit"] and
            h.fingerprint(scripts) == prior["files"] and bind([], False) == snapshot,
            "LANDSCAPE_HISTORY")
    phase = landscape.Phase(previous)
    linked = landscape.link(scripts)
    digests = h.fingerprint(linked)
    h.check(set(digests) == {"host", "mesh", "detail"} and len(set(digests.values())) == 3 and
            {k for k in digests if digests[k] != prior["files"][k]} == {"host"}, "LANDSCAPE_API")
    info = dict(schema=1, project=key, release=release, scope="landscape-display",
                identity=snapshot["binding"], source=h.sha(h.canonical(request["height"])),
                densityRelease=older, densitySeal=prior["seal"], heightProof=request["proof"],
                bindings=h.sha(h.canonical(request["bindings"])), files=digests,
                observer=phase.observer_digest(), views=landscape.VIEWS)
    return _ledger(store, request, guard, bind, snapshot, info, linked, roles, point, phase)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=9_004_096))
