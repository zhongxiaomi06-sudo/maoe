"""Check two bound GLBs in memory. Rendering requires explicit, prior proof bindings."""

import base64
import json
import math
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
from helmet_glb_graph import graph  # noqa: E402
from helmet_glb_mesh import geometry  # noqa: E402
from helmet_glb_motion import motion  # noqa: E402

check = h.check
LIMIT = 8_000_000
# Public structural counts from the inventory. Digests are supplied by the
# project window from its private pre-existing record, never learned on load.
PROFILES = (
    dict(bytes=5538452, jsonBytes=65588, binBytes=5472836, nodes=43, meshes=1,
         views=253, accessors=250, vertices=18988, indices=62589,
         skins=1, joints=41, images=3, strided=0, channels=246),
    dict(bytes=188464, jsonBytes=19320, binBytes=169116, nodes=23, meshes=17,
         views=69, accessors=69, vertices=4738, indices=27348,
         skins=0, joints=0, images=0, strided=34, channels=9),
)


def _reject(_):
    raise ValueError("GLB_JSON")


def _parse(raw):
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=h.unique, parse_constant=_reject)
    except (ValueError, RecursionError):
        raise ValueError("GLB_JSON") from None
    check(type(doc) is dict, "GLB_OBJECT")
    return doc


def _screen(doc):
    count = 0
    todo = [(doc, 0)]
    while todo:
        obj, depth = todo.pop()
        count += 1
        check(count <= 50000 and depth <= 32, "GLB_LIMIT")
        if type(obj) is dict:
            check(not obj.keys() & {"uri", "extensions", "extensionsUsed",
                                    "extensionsRequired", "sparse", "targets"}, "GLB_FEATURE")
            todo.extend((value, depth+1) for value in obj.values())
        elif type(obj) is list:
            todo.extend((value, depth+1) for value in obj)
        elif type(obj) is float:
            check(math.isfinite(obj), "GLB_NUMBER")


def _read_table(doc, key, count):
    rows = doc.get(key, [])
    check(type(rows) is list and len(rows) == count and
          all(type(item) is dict for item in rows), "GLB_TABLE")
    return rows


def _pieces(blob, profile):
    check(len(blob) >= 28 and len(blob) == profile["bytes"], "GLB_SIZE")
    tag, version, size, length, kind = struct.unpack_from("<4sIII4s", blob)
    check(tag == b"glTF" and version == 2 and size == len(blob), "GLB_HEADER")
    check(kind == b"JSON" and length == profile["jsonBytes"]
          and 0 < length <= min(1_000_000, size-28) and length % 4 == 0, "GLB_JSON_BLOCK")
    end = 20 + length
    amount, kind = struct.unpack_from("<I4s", blob, end)
    check(kind == b"BIN\0" and amount == profile["binBytes"] and amount % 4 == 0
          and end+8+amount == size, "GLB_BIN_BLOCK")
    doc = _parse(blob[20:end])
    _screen(doc)
    check(type(doc.get("asset")) is dict and doc["asset"].get("version") == "2.0", "GLB_ASSET")
    buffer, = _read_table(doc, "buffers", 1)
    used = buffer.get("byteLength")
    check(type(used) is int and 0 < used <= amount <= used+3 and
          blob[end+8+used:] == bytes(amount-used), "GLB_PADDING")
    try:
        h.archive._validate({"model.glb": blob}, ())
    except Exception:
        raise ValueError("GLB_ARCHIVE") from None
    return doc, blob[end+8:end+8+used]


def _resources(doc, binary, profile):
    views = _read_table(doc, "bufferViews", profile["views"])
    accessors = _read_table(doc, "accessors", profile["accessors"])
    images = _read_table(doc, "images", profile["images"])
    _read_table(doc, "meshes", profile["meshes"])
    _read_table(doc, "nodes", profile["nodes"])
    _read_table(doc, "skins", profile["skins"])
    _read_table(doc, "scenes", 1)
    spans = []
    for v in views:
        offset, length = v.get("byteOffset", 0), v.get("byteLength")
        check(type(v.get("buffer")) is int and v["buffer"] == 0 and
              type(offset) is type(length) is int and 0 <= offset and 0 < length
              and offset+length <= len(binary), "GLB_SPAN")
        spans.append((offset, offset+length))
    strides = [v["byteStride"] for v in views if "byteStride" in v]
    check(len(strides) == profile["strided"] and all(
        type(n) is int and n == 12 for n in strides), "GLB_STRIDE")
    # Images remain opaque. Reject overlap with a geometry view and never
    # instantiate an image decoder or expose an embedded payload in a receipt.
    picture_views = set()
    for img in images:
        i = img.get("bufferView")
        check(type(i) is int and 0 <= i < len(views) and i not in picture_views and
              img.get("mimeType") in ("image/png", "image/jpeg") and
              "byteStride" not in views[i], "GLB_IMAGE")
        start, end = spans[i]
        check(all(j == i or b <= start or a >= end for j, (a, b) in enumerate(spans)),
              "GLB_OVERLAP")
        picture_views.add(i)
    for acc in accessors:
        i = acc.get("bufferView")
        check(type(i) is int and 0 <= i < len(views) and i not in picture_views and
              acc.get("normalized", False) is False, "GLB_ACCESSOR")
    return dict(views=len(views), accessors=len(accessors), images=len(images),
                strided=len(strides))


def _verified_model(blob, digest, profile):
    check(type(blob) is bytes and type(digest) is str and h.sha(blob) == digest, "GLB_DIGEST")
    doc, binary = _pieces(blob, profile)
    evidence = dict(bytes=len(blob), jsonBytes=profile["jsonBytes"],
                    binBytes=len(blob)-28-profile["jsonBytes"])
    evidence.update(_resources(doc, binary, profile))
    evidence.update(graph(doc))
    evidence.update(geometry(doc, binary))
    check(set(evidence) == set(profile) | {"roots", "reachable", "instances", "primitives",
          "triangles", "degenerate", "skinned"} and
          all(type(n) is int and n >= 0 for n in evidence.values()) and
          all(evidence[k] == v for k, v in profile.items()), "GLB_INVENTORY")
    return evidence, doc, binary


def inspect_model(blob, digest, profile):
    return _verified_model(blob, digest, profile)[0]


def verify(req):
    fields = {"sha256", "models"}
    geometry_fields = fields | {"geometryProof"}
    surface_fields = geometry_fields | {"motionProof"}
    decode_fields = surface_fields | {"surfaceProof", "textureProbe"}
    pose_fields = surface_fields | {"surfaceProof", "textureProof", "poseProbe"}
    check(type(req) is dict and set(req) in (fields, geometry_fields, surface_fields,
                                              decode_fields, pose_fields) and
          all(type(req[k]) is list and len(req[k]) == 2 for k in fields), "GLB_INPUT")
    extended = "geometryProof" in req
    for name in ("geometry", "motion", "surface", "texture"):
        key = name + "Proof"
        if key in req:
            check(type(req[key]) is str and h.HEX.fullmatch(req[key]),
                  "GLB_"+name.upper()+"_PROOF")
    if "textureProbe" in req:
        check(req["textureProbe"] is True, "GLB_INPUT")
    rendering = "poseProbe" in req
    if rendering:
        check(req["poseProbe"] is True, "GLB_INPUT")
    pins = req["sha256"]
    check(all(type(p) is str and re.fullmatch("[a-f0-9]{64}", p) for p in pins)
          and pins[0] != pins[1], "GLB_BINDING")
    results, pending, models = [], [], []
    for i, profile in enumerate(PROFILES):
        encoded = req["models"][i]
        check(type(encoded) is str and len(encoded) == 4*((profile["bytes"]+2)//3), "GLB_SIZE")
        try:
            body = base64.b64decode(encoded, validate=True)
        except ValueError:
            raise ValueError("GLB_ENCODING") from None
        check(base64.b64encode(body).decode("ascii") == encoded, "GLB_ENCODING")
        stats, doc, binary = _verified_model(body, pins[i], profile)
        results.append(stats)
        if extended:
            pending.append((doc, binary))
        if rendering:
            models.append(body)
        del body, doc, binary
    proof = h.sha(h.canonical(["scene-glb", 1, pins, results]))
    report = dict(status="static", models=results, proof=proof, executed=False, accepted=False)
    if extended:
        check(proof == req["geometryProof"], "GLB_GEOMETRY_PROOF")
        curves = [motion(doc, binary) for doc, binary in pending]
        report.update(motion=curves,
                      motionProof=h.sha(h.canonical(["scene-glb-motion", 1, proof, curves])))
    if "motionProof" in req:
        check(report["motionProof"] == req["motionProof"], "GLB_MOTION_PROOF")
        from helmet_glb_surface import surface
        from helmet_glb_image import images

        groups = [images(doc, binary) for doc, binary in pending]
        rows = [[item for item, _ in group] for group in groups]
        surfaces = [surface(doc, binary) for doc, binary in pending]
        stamp = h.sha(h.canonical(["scene-glb-surface", 1, req["motionProof"], surfaces, rows]))
        report.update(surfaces=surfaces, images=rows, surfaceProof=stamp)
        if rendering or "textureProbe" in req:
            check(req["surfaceProof"] == stamp, "GLB_SURFACE_PROOF")
        if "textureProbe" in req:
            from helmet_glb_texture import observe

            probe = observe(groups)
            token = h.sha(h.canonical(["scene-glb-texture", 1, stamp, probe]))
            report.update(status="observed", textureProbe=probe, textureProof=token)
        if rendering:
            _render(req, report, groups, models)
    return report


def _render(req, report, groups, models):
    from helmet_glb_texture import _input, receipt

    _input(groups)
    prior = h.sha(h.canonical(["scene-glb-texture", 1, report["surfaceProof"], receipt()]))
    check(req["textureProof"] == prior, "GLB_TEXTURE_PROOF")
    from helmet_glb_library import read_library
    from helmet_glb_render import observe

    files, library = read_library()
    expected = [dict(meshes=row["instances"], skinnedMeshes=row["skins"], joints=row["joints"],
                     tracks=row["channels"], clips=tracks["animations"])
                for row, tracks in zip(report["models"], report["motion"], strict=True)]
    evidence = observe(files, models, report["images"], expected)
    token = h.sha(h.canonical(["scene-glb-pose", 1, prior, library, evidence]))
    report.update(status="observed", textureProof=prior, libraryProof=library,
                  poseProbe=evidence, poseProof=token)


def main():
    try:
        check(len(sys.argv) == 1, "GLB_INPUT")
        raw = sys.stdin.buffer.read(LIMIT+1)
        check(len(raw) <= LIMIT, "GLB_LIMIT")
        report = verify(_parse(raw))
    except Exception as exc:
        code = h.reason(exc)
        print(json.dumps(dict(status="blocked", code=code if code.startswith("GLB_") else "GLB_INPUT",
                              executed=False, accepted=False)))
        return 2
    print(h.canonical(report).decode("ascii"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
