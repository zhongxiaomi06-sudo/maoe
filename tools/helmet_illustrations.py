"""Static, in-memory check of a pinned renderer and its original PNG references."""

import argparse
import base64
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_atlas_png as png  # noqa: E402
import helmet_physics_inputs as physics  # noqa: E402
import helmet_track as track  # noqa: E402


def check_art(extra, *, material=False):
    h.check(type(extra) is dict and set(extra) == {
        "path", "source", "sha256", "resources", "resourceSha256", "rows", "images",
    }, "ATLAS_INPUT")
    for key, pin in (("source", "sha256"), ("resources", "resourceSha256")):
        text = extra[key]
        h.check(type(text) is str and text and "\0" not in text, "ATLAS_SOURCE")
        raw = text.encode("utf-8")
        h.check(len(raw) <= 1_000_000 and h.sha(raw) == extra[pin], "ATLAS_HASH")
        h.check(not h.archive.SECRETS.search(raw), "CREDENTIALS")
    values = extra["images"]
    h.check(type(values) is list and len(values) == 22, "ATLAS_INPUT")
    blobs = []
    for text in values:
        h.check(type(text) is str and 0 < len(text) <= 7_000_000, "ATLAS_IMAGE")
        raw = base64.b64decode(text, validate=True)
        h.check(base64.b64encode(raw).decode() == text, "ATLAS_IMAGE")
        blobs.append(raw)
    sizes = png.verify(extra["rows"], blobs)
    if material:
        return sizes, {f"art/{i:02}.png": blob for i, blob in enumerate(blobs)}
    return sizes


def inspect(store, req, *, sealed=None):
    h.check(type(req) is dict and set(req) == {
        "source", "modules", "runner", "plans", "drawing",
    }, "ATLAS_INPUT")
    prior = {k: v for k, v in req.items() if k != "drawing"}
    track.validate(prior)
    spec = track.spec(prior)
    drawing = req["drawing"]
    if sealed is not None:
        h.check(type(sealed) is dict and set(sealed) == {"proof", "linked"}, "ATLAS_SEAL")
        h.require_hash(sealed["linked"])
        h.require_hash(sealed["proof"])
        dimensions, tiles = check_art(drawing, material=True)
    else:
        dimensions = check_art(drawing)
    baseline = physics.compile_pinned(store, spec)
    images = h.inputs(store, spec["source"])
    h.check(h.fingerprint(images) == physics._bindings(spec), "DATA_HASH")
    metadata = {k: v for k, v in drawing.items() if k != "images"}
    if sealed is not None:
        sources, result, script = h.compile_modules(
            store, prior, images, drawing_probe=metadata, drawing_digest=sealed["linked"])
    else:
        sources, result = h.compile_modules(store, prior, images, drawing_probe=metadata)
    h.check(sources == spec["sha256"] and h.sha(baseline) == result["original"], "PHYSICS_HASH")
    rows = drawing["rows"]
    # Bytes erased by transpilation and aliases of the same output must still
    # identify different inputs. No script or file name leaves the tool.
    proof = h.sha(h.canonical(["art-v1", prior, sources, h.fingerprint(images),
                               drawing["path"], drawing["sha256"], drawing["resourceSha256"],
                               rows, dimensions, result]))
    if sealed is not None:
        h.check(proof == sealed["proof"], "ATLAS_SEAL")
        return dimensions, tiles, script
    return dict(status="static", executed=False, runnable=False, accepted=False,
                proof=proof,
                images=len(rows), atlasBytes=sum(r[2] for r in rows[:-1]), skyBytes=rows[-1][2],
                sizeDigest=h.sha(h.canonical(dimensions)), inputs=h.sha(h.canonical(sources)),
                mapping=result["atlas"], original=result["original"], linked=result["linked"],
                bytes=result["bytes"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        limit = 32 * 1024**2
        raw = sys.stdin.buffer.read(limit + 1)
        h.check(len(raw) <= limit, "LIMIT")
        request = json.loads(raw.decode(), object_pairs_hook=h.unique)
        with h.controller_session(args.project, args.release) as (store, guard, _):
            result = inspect(store, request)
            guard()
        print(h.canonical(result).decode())
        return 0
    except Exception as exc:
        print(h.canonical(dict(status="blocked", code=h.reason(exc), executed=False,
                               accepted=False, runnable=False)).decode())
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
