"""Core glTF 2 material and vertex-stream checks. No image access or rendering."""

import math
import re
import sys

from helmet_glb_mesh import _bounds, _check, _layouts, _lookup, _uint


_SLOTS = ("baseColor", "metallicRoughness", "normal", "occlusion", "emissive")
_ALPHA = {"OPAQUE": "opaqueMaterials", "MASK": "maskMaterials", "BLEND": "blendMaterials"}
_FILTERS = {
    "magFilter": (9728, 9729),
    "minFilter": (9728, 9729, 9984, 9985, 9986, 9987),
    "wrapS": (33071, 33648, 10497),
    "wrapT": (33071, 33648, 10497),
}
_MAX = sys.float_info.max
MAX_FLOATS = 2_000_000


def _record(value, keys):
    _check(type(value) is dict and value.keys() <= keys | {"extras"}
           and type(value.get("name", "")) is str, "GLB_SURFACE_FIELDS")


def _number(value, low=0, high=1):
    _check(type(value) in (int, float) and low <= value <= high, "GLB_FACTOR")


def _color(value, size):
    _check(type(value) is list and len(value) == size, "GLB_COLOR")
    for n in value:
        _number(n)


def _textures(textures, samplers, images):
    for sampler in samplers:
        _record(sampler, {"name", *_FILTERS})
        for k, choices in _FILTERS.items():
            if k in sampler:
                _check(_uint(sampler[k]) and sampler[k] in choices, "GLB_FILTER")
    for texture in textures:
        _record(texture, {"name", "source", "sampler"})
        _lookup(images, texture.get("source"))
        if "sampler" in texture:
            _lookup(samplers, texture["sampler"])


def _material(item, textures, counts):
    _record(item, {"name", "pbrMetallicRoughness", "normalTexture", "occlusionTexture",
                   "emissiveTexture", "emissiveFactor", "alphaMode", "alphaCutoff", "doubleSided"})
    pbr = item.get("pbrMetallicRoughness", {})
    _record(pbr, {"baseColorFactor", "baseColorTexture", "metallicFactor",
                  "roughnessFactor", "metallicRoughnessTexture"})
    _number(pbr.get("metallicFactor", 1))
    _number(pbr.get("roughnessFactor", 1))
    _color(pbr.get("baseColorFactor", [1]*4), 4)
    _color(item.get("emissiveFactor", [0]*3), 3)
    alpha = item.get("alphaMode", "OPAQUE")
    _check(type(alpha) is str and alpha in _ALPHA and
           ("alphaCutoff" not in item or alpha == "MASK"), "GLB_ALPHA")
    _number(item.get("alphaCutoff", 0.5), high=_MAX)
    counts[_ALPHA[alpha]] += 1
    double = item.get("doubleSided", False)
    _check(type(double) is bool, "GLB_DOUBLE_SIDED")
    counts["doubleSided"] += int(double)
    slots = []
    for name in _SLOTS:
        source = pbr if name in _SLOTS[:2] else item
        key = name + "Texture"
        if key not in source:
            continue
        slot = source[key]
        allowed = {"normal": {"scale"}, "occlusion": {"strength"}}.get(name, set())
        _record(slot, {"index", "texCoord"} | allowed)
        _lookup(textures, slot.get("index"))
        uv = slot.get("texCoord", 0)
        _check(_uint(uv), "GLB_TEXCOORD")
        _number(slot.get("strength", 1))
        _number(slot.get("scale", 1), -_MAX, _MAX)
        counts[name + "Slots"] += 1
        slots.append((slot["index"], uv))
    return slots


def _stream(layout, binary, n, role, budget):
    a = layout.accessor
    widths = {"NORMAL": (3,), "TANGENT": (4,), "TEXCOORD": (2,), "COLOR": (3, 4)}[role]
    _check(a["type"] in {f"VEC{w}" for w in widths} and a["componentType"] == 5126
           and a["count"] == n and layout.target != 34963, "GLB_SURFACE_FORMAT")
    width = int(a["type"][-1])
    budget -= n * width
    _check(budget >= 0, "GLB_SURFACE_LIMIT")
    low, high = [math.inf] * width, [-math.inf] * width
    for row in layout.rows(binary, f"{width}f"):
        _check(all(map(math.isfinite, row)), "GLB_SURFACE_NUMBER")
        if role in ("NORMAL", "TANGENT"):
            _check(abs(math.hypot(*row[:3])-1) <= 1e-4, "GLB_NORMAL")
            _check(role != "TANGENT" or row[3] in (-1, 1), "GLB_TANGENT")
        if role == "COLOR":
            _check(0 <= min(row) and max(row) <= 1, "GLB_COLOR")
        if "min" in a or "max" in a:
            for i, value in enumerate(row):
                low[i] = min(low[i], value)
                high[i] = max(high[i], value)
    _bounds(a, "min", low)
    _bounds(a, "max", high)
    return budget


def _attributes(attrs, layouts, binary, counts, budget):
    n = _lookup(layouts, attrs["POSITION"]).accessor["count"]
    indexed = {"TEXCOORD": set(), "COLOR": set()}
    _check("TANGENT" not in attrs or "NORMAL" in attrs, "GLB_TANGENT")
    for key, i in attrs.items():
        if key in ("POSITION", "JOINTS_0", "WEIGHTS_0"):
            continue  # Already validated by geometry().
        role = key
        if key not in ("NORMAL", "TANGENT"):
            match = re.fullmatch(r"(TEXCOORD|COLOR)_(0|[1-9][0-9]{0,4})", key)
            _check(match, "GLB_SEMANTIC")
            role = match[1]
            indexed[role].add(int(match[2]))
        budget = _stream(_lookup(layouts, i), binary, n, role, budget)
    for indices in indexed.values():
        _check(indices == set(range(len(indices))), "GLB_SEMANTIC")
    uv = indexed["TEXCOORD"]
    counts["uvSets"] += len(uv)
    counts["uvVertices"] += len(uv) * n
    counts["normalVertices"] += n if "NORMAL" in attrs else 0
    return uv, budget


def surface(doc, binary):
    """Requires bound resources, graph, geometry and motion. Count primitive uses, not instances."""
    layouts = list(_layouts(doc, len(binary)))
    materials, textures, samplers, images = (doc.get(k, []) for k in
                                            ("materials", "textures", "samplers", "images"))
    _check(all(type(rows) is list for rows in (materials, textures, samplers, images)),
           "GLB_SURFACE_TABLE")
    _textures(textures, samplers, images)
    counts = dict(materials=len(materials), usedMaterials=0, defaultPrimitives=0,
                  texturedPrimitives=0, textures=len(textures), samplers=len(samplers),
                  baseColorSlots=0, metallicRoughnessSlots=0, normalSlots=0, occlusionSlots=0,
                  emissiveSlots=0, opaqueMaterials=0, maskMaterials=0, blendMaterials=0,
                  doubleSided=0, uvSets=0, uvVertices=0, normalVertices=0,
                  usedTextures=0, usedImages=0)
    bindings = [_material(item, textures, counts) for item in materials]
    used, active = set(), set()
    budget = MAX_FLOATS
    for mesh in doc["meshes"]:
        _record(mesh, {"name", "primitives"})
        for primitive in mesh["primitives"]:
            _record(primitive, {"attributes", "indices", "mode", "material"})
            uv, budget = _attributes(primitive["attributes"], layouts, binary, counts, budget)
            if "material" not in primitive:
                counts["defaultPrimitives"] += 1
                continue
            material = primitive["material"]
            slots = _lookup(bindings, material)
            used.add(material)
            counts["texturedPrimitives"] += int(bool(slots))
            for texture, index in slots:
                _check(index in uv, "GLB_TEXCOORD")
                active.add(texture)
    counts.update(usedMaterials=len(used), usedTextures=len(active),
                  usedImages=len({textures[i]["source"] for i in active}))
    return counts
