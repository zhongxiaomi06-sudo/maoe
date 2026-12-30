"""Compare an independent normal diagnostic with the audited landscape footprint."""

import asyncio
from collections import Counter
import io
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_landscape as display  # noqa: E402
import helmet_relief_probe as relief  # noqa: E402

h, terrain = display.h, display.terrain
check = h.check
LIMIT = 9_005_120
FIELDS = display.FIELDS | {"landscapeRelease", "landscapeSeal"}
_ERRORS = {"RELIEF_" + n for n in (
    "IMAGE ALPHA BACKGROUND COLORS COVERAGE GEOMETRY MASK CONTRAST DECODE").split()}


def _spread(histogram, total):
    # Nearest-rank percentiles of the foreground alone, one byte channel at a time.
    def quantile(channel, rank):
        count = 0
        for i, n in enumerate(channel):
            count += n
            if count * 10 >= rank * total:
                return i
        raise ValueError("RELIEF_COVERAGE")

    return max(quantile(channel, 9) - quantile(channel, 1) for channel in
               (histogram[i:i+256] for i in (0, 256, 512)))


def _pixels(blob, size, row):
    # The original PNG check bounds dimensions, chunks and decoded rows first.
    try:
        digest = relief.frame(blob, size)
    except Exception:
        raise ValueError("RELIEF_IMAGE") from None
    check(digest == row["sha256"], "RELIEF_IMAGE")
    try:
        from PIL import Image, ImageChops
        with Image.open(io.BytesIO(blob), formats=("PNG",)) as image:
            check(image.size == size and image.mode in ("RGB", "RGBA") and
                  "transparency" not in image.info and image.n_frames == 1, "RELIEF_IMAGE")
            if image.mode == "RGBA":
                check(image.getextrema()[3] == (255, 255), "RELIEF_ALPHA")
            rgb = image.convert("RGB")
    except Exception as exc:
        code = h.reason(exc)
        raise ValueError(code if code in _ERRORS else "RELIEF_DECODE") from None

    w, height = size
    background = rgb.getpixel((0, 0))
    check(all(rgb.getpixel(pos) == background for pos in
              ((w-1, 0), (0, height-1), (w-1, height-1))), "RELIEF_BACKGROUND")
    # Never threshold luminance. A single level in any channel counts at the edge.
    r, g, b = ImageChops.difference(rgb, Image.new("RGB", size, background)).split()
    mask = ImageChops.lighter(r, ImageChops.lighter(g, b)).point([0]+[1]*255)
    bits = mask.tobytes()
    pixels = bits.count(1)
    check(0 < pixels < w*height and pixels == row["pixels"], "RELIEF_COVERAGE")
    colors = rgb.getcolors(4096)
    if colors is None:
        # The GPU reports at most 4096 colors. The mode must still include all
        # foreground pixels, so count packed 32-bit values without quantizing.
        packed = memoryview(rgb.convert("RGBA").tobytes()).cast("I")
        counts = Counter(packed)
        del counts[packed[0]]
        dominant, palette = max(counts.values()), 4096
    else:
        dominant = max(count for count, color in colors if color != background)
        palette = len(colors)
    check(palette == row["colors"], "RELIEF_COLORS")
    stats = dict(width=w, height=height, pixels=pixels, mask=h.sha(bits),
                 coveragePpm=pixels*1_000_000//(w*height), colors=palette,
                 dominantPpm=dominant*1_000_000//pixels,
                 spread=_spread(rgb.histogram(mask), pixels))
    return background, bits, stats


def _compare(reference, sample, pictures):
    check(type(pictures) is tuple and len(pictures) == len(relief.VIEWS), "RELIEF_IMAGE")
    comparison = []
    for (old, background, mask), size, row, data in zip(
            reference, relief.VIEWS, sample["frames"], pictures, strict=True):
        check((old["meshes"], old["triangles"]) == (row["meshes"], row["triangles"]),
              "RELIEF_GEOMETRY")
        current, bits, stats = _pixels(data, size, row)
        check(current == background, "RELIEF_BACKGROUND")
        check(bits == mask, "RELIEF_MASK")
        check(stats["spread"] >= 16, "RELIEF_CONTRAST")
        comparison.append(stats)
    return comparison


def _result(summary, sample, pictures, phase, reference):
    if type(sample) is dict and set(sample) == {"blocked"}:
        code = sample["blocked"]
        check(type(code) is str and code in phase.CODES | _ERRORS, "RELIEF_RECEIPT")
        return dict(summary, status="blocked", code=code)
    result = terrain._result(summary, sample, phase)
    result["comparison"] = _compare(reference, sample, pictures)
    return result


def _record(folder, summary, assets, observer, phase, reference, stable):
    stamp = h.lab.private(folder).stat()
    scripts, roles, point = assets
    try:
        sample = asyncio.run(terrain.probe.run(scripts, summary["files"], roles, point,
                                               observer, ground=phase))
        phase.validate(sample)
        result = _result(summary, sample, phase.pictures, phase, reference)
    except Exception as exc:
        code = h.reason(exc)
        if code not in phase.CODES | _ERRORS:
            code = "TERRAIN_BROWSER"
        result = _result(summary, {"blocked": code}, (), phase, reference)
    stable()
    check(os.path.samestat(h.lab.private(folder).stat(), stamp), "RELIEF_CHANGED")
    if result["status"] == "observed":
        with display.frames.FrameStore(folder) as output:
            for leaf, data in zip(display._NAMES, phase.pictures, strict=True):
                output.write(folder / leaf, data)
    raw = h.canonical(result)
    h.save(folder / "report.json", raw)
    h.save(folder / "receipt.sha256", h.sha(raw).encode())


def _audit(folder, summary, manifest, phase, reference):
    h.lab.private(folder)
    names = {"manifest.json", "report.json", "receipt.sha256"}
    check(h.regular(folder / "manifest.json", 4096) == manifest, "RELIEF_CHANGED")
    data = h.regular(folder / "report.json", 8192)
    check(h.regular(folder / "receipt.sha256", 64) == h.sha(data).encode(), "RELIEF_CHANGED")
    report = json.loads(data, object_pairs_hook=h.unique)
    check(type(report) is dict, "RELIEF_RECEIPT")
    pictures = ()
    if report.get("status") == "observed":
        names.update(display._NAMES)
        pictures = tuple(h.regular(folder / name, 9_000_000) for name in display._NAMES)
    sample = report.get("sample", {"blocked": report.get("code")})
    checked = _result(summary, sample, pictures, phase, reference)
    check(h.canonical(checked) == data and {p.name for p in folder.iterdir()} == names,
          "RELIEF_CHANGED")
    return checked


def _previous(store, key, request, guard, bind, snapshot):
    release, older = request["landscapeRelease"], request["densityRelease"]
    terrain.trial._history(older, release)
    old = {k: request[k] for k in display.density.FIELDS}
    old["audit"] = request["densitySeal"]
    prior, scripts, roles, point, density = display.density._handoff(
        store, key, older, old, guard, bind, rebuild=True)
    check(prior["status"] == "observed" and prior["scope"] == "density-contact" and
          prior["readOnly"] is prior["verified"] is True and prior["seal"] == old["audit"] and
          h.fingerprint(scripts) == prior["files"] and bind([], False) == snapshot,
          "RELIEF_HISTORY")
    linked = display.landscape.link(scripts)
    phase = display.landscape.Phase(density)
    info = dict(schema=1, project=key, release=release, scope="landscape-display",
                identity=snapshot["binding"], source=h.sha(h.canonical(request["height"])),
                densityRelease=older, densitySeal=prior["seal"], heightProof=request["proof"],
                bindings=h.sha(h.canonical(request["bindings"])), files=h.fingerprint(linked),
                observer=phase.observer_digest(), views=display.landscape.VIEWS)
    # The prior ledger receives only an audit. It checks the claim, the exact
    # manifest and receipt and the complete historical image set.
    audit = {k: request[k] for k in display.FIELDS}
    audit["audit"] = request["landscapeSeal"]
    shown = display._ledger(store, audit, guard, bind, snapshot, info, linked, roles, point, phase)
    check(shown["status"] == "observed" and shown["readOnly"] is shown["verified"] is True,
          "RELIEF_HISTORY")
    folder = h.lab.private(store / "helmet" / "landscapes" / shown["seal"])
    reference = []
    for row, size, leaf in zip(shown["sample"]["frames"], relief.VIEWS, display._NAMES, strict=True):
        bg, mask, _ = _pixels(h.regular(folder / leaf, 9_000_000), size, row)
        reference.append((row, bg, mask))
    return info, (linked, roles, point), relief.Phase(density), reference


def handoff(store, key, release, request, guard, bind):
    guard()
    check(type(request) is dict and set(request) in
          (FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "SCOPE")
    for field in {"landscapeSeal", "densitySeal", "confirm", "audit"}.intersection(request):
        h.require_hash(request[field])
    terrain.trial._history(request["landscapeRelease"], release)
    snapshot = bind([], False)
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])

    def stable():
        guard()
        check(bind([], False) == snapshot, "RELIEF_CHANGED")

    old, assets, phase, reference = _previous(store, key, request, guard, bind, snapshot)
    info = dict(old, release=release, scope="relief-display", observer=phase.observer_digest(),
                landscapeRelease=old["release"], landscapeSeal=request["landscapeSeal"])
    check(info["observer"] != old["observer"], "RELIEF_OBSERVER")
    manifest = h.canonical(info)
    seal = h.sha(manifest)
    summary = dict(seal=seal, release=release, scope=info["scope"], privateOnly=True,
                   modelCalls=0, accepted=False, submitted=False, files=info["files"])
    stable()
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    check(request["confirm" if start else "audit"] == seal, "RELIEF_CHANGED")
    source = request["height"]["host"]["hostSha256"]
    root = h.lab.private(h.lab.private(store / "helmet") / "reliefs", start)
    folder = root / seal
    claim = root / (h.sha(h.canonical([key, release, source])) + ".claim")
    if start:
        check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        check(bind([], True) == snapshot, "RELIEF_CHANGED")
        stable()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        stamp = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", manifest)
        _record(folder, summary, assets, info["observer"], phase, reference, stable)
        check(os.path.samestat(h.lab.private(folder).stat(), stamp), "RELIEF_CHANGED")
    check(h.regular(claim, 64) == seal.encode(), "RELIEF_CHANGED")
    report = _audit(folder, summary, manifest, phase, reference)
    stable()
    return dict(report, current=True, verified=True, readOnly=not start)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
