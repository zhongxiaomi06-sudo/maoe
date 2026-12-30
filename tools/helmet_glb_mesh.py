"""Bounded in-memory geometry checks for the two uncompressed GLB roles."""

import math
import struct
from typing import NamedTuple


_SIZE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
_SHAPE = {"SCALAR": (1, 1), "VEC2": (1, 2), "VEC3": (1, 3), "VEC4": (1, 4),
          "MAT2": (2, 2), "MAT3": (3, 3), "MAT4": (4, 4)}
_FLOAT = struct.Struct("<f")


def _check(ok, code):
    if not ok:
        raise ValueError(code)


def _uint(value):
    return type(value) is int and value >= 0


def _lookup(items, i):
    _check(_uint(i) and i < len(items), "GLB_REFERENCE")
    return items[i]


class _Layout(NamedTuple):
    accessor: dict
    start: int
    step: int
    target: int
    strided: bool

    def rows(self, binary, fmt):
        read = struct.Struct("<" + fmt).unpack_from
        for i in range(self.accessor["count"]):
            yield read(binary, self.start + i * self.step)


def _layouts(doc, size):
    views, accessors = doc.get("bufferViews"), doc.get("accessors")
    _check(type(views) is list and views and type(accessors) is list and accessors,
           "GLB_LAYOUT")
    for view in views:
        _check(type(view) is dict and _uint(view.get("buffer")) and view["buffer"] == 0,
               "GLB_BUFFER")
        start, length = view.get("byteOffset", 0), view.get("byteLength")
        _check(_uint(start) and _uint(length) and 0 < length <= size - start, "GLB_VIEW")
        if "byteStride" in view:
            step = view["byteStride"]
            _check(_uint(step) and 4 <= step <= 252 and step % 4 == 0, "GLB_STRIDE")
        if "target" in view:
            _check(_uint(view["target"]) and view["target"] in (34962, 34963), "GLB_TARGET")

    for a in accessors:
        _check(type(a) is dict and "sparse" not in a and a.get("normalized", False) is False,
               "GLB_ACCESSOR")
        view = _lookup(views, a.get("bufferView"))
        kind, component = a.get("type"), a.get("componentType")
        count, offset = a.get("count"), a.get("byteOffset", 0)
        _check(type(kind) is str and kind in _SHAPE and _uint(component) and component in _SIZE
               and _uint(count) and count and _uint(offset), "GLB_ACCESSOR")
        columns, rows = _SHAPE[kind]
        unit = _SIZE[component]
        start = view.get("byteOffset", 0) + offset
        _check(offset % unit == start % unit == 0 and (columns == 1 or start % 4 == 0),
               "GLB_ALIGNMENT")
        # Matrix columns start on four-byte boundaries. The last column can omit end padding.
        column = unit * rows
        pitch = (column + 3) & ~3 if columns > 1 else column
        step = view.get("byteStride", pitch * columns)
        _check(step >= pitch * columns, "GLB_STRIDE")
        end = offset + (count - 1) * step + (columns - 1) * pitch + column
        _check(end <= view["byteLength"], "GLB_ACCESSOR_RANGE")
        yield _Layout(a, start, step, view.get("target", 0), "byteStride" in view)


def _expect(layout, shape, components):
    a = layout.accessor
    _check(a["type"] == shape and a["componentType"] in components, "GLB_FORMAT")


def _bounds(a, key, actual):
    if key not in a:
        return
    values = a[key]
    _check(type(values) is list and len(values) == len(actual), "GLB_BOUNDS")
    for value, measured in zip(values, actual):
        _check(type(value) in (int, float), "GLB_BOUNDS")
        if a["componentType"] == 5126:
            try:
                value = _FLOAT.unpack(_FLOAT.pack(value))[0]
            except (OverflowError, struct.error):
                raise ValueError("GLB_BOUNDS") from None
        _check(value == measured, "GLB_BOUNDS")


def _positions(layout, binary):
    points = list(layout.rows(binary, "fff"))
    _check(all(math.isfinite(x) for p in points for x in p), "GLB_COORDINATE")
    for key, op in (("min", min), ("max", max)):
        _bounds(layout.accessor, key, [op(p[i] for p in points) for i in range(3)])
    # Every finite float32 lies on the 2**-149 lattice. Integer cross products
    # distinguish exact collinearity even for tiny faces beside large coordinates.
    return [tuple(int(x * (1 << 149)) for x in p) for p in points]


def _degenerate(a, b, c):
    x, y, z = (v - u for u, v in zip(a, b))
    i, j, k = (v - u for u, v in zip(a, c))
    return x * j == y * i and y * k == z * j and z * i == x * k


def _skin(attrs, joints, binary):
    names = {k for k in attrs if k.startswith(("JOINTS_", "WEIGHTS_"))}
    _check(names == ({"JOINTS_0", "WEIGHTS_0"} if joints else set()), "GLB_SKIN")
    if not joints:
        return
    slots, weights = attrs["JOINTS_0"], attrs["WEIGHTS_0"]
    _expect(slots, "VEC4", (5121, 5123))
    _expect(weights, "VEC4", (5126,))
    fmt = "4B" if slots.accessor["componentType"] == 5121 else "4H"
    for row in slots.rows(binary, fmt):
        _check(max(row) < joints, "GLB_SLOT")
    for row in weights.rows(binary, "4f"):
        _check(all(0 <= w <= 1 for w in row) and abs(sum(row) - 1) <= 1e-5, "GLB_WEIGHT")


def geometry(doc, binary):
    """Check an already bound document and its single, unpadded BIN payload."""
    _check(type(doc) is dict and type(binary) is bytes and binary, "GLB_INPUT")
    layouts = list(_layouts(doc, len(binary)))
    meshes, skins = doc.get("meshes"), doc.get("skins", [])
    _check(type(meshes) is list and meshes and type(skins) is list and len(skins) <= 1,
           "GLB_STRUCTURE")
    joints = 0
    if skins:
        _check(type(skins[0]) is dict, "GLB_SKIN")
        ids = skins[0].get("joints")
        _check(type(ids) is list and ids and all(_uint(i) for i in ids)
               and len(set(ids)) == len(ids), "GLB_SKIN")
        joints = len(ids)

    vertices = indices = degenerate = 0
    for mesh in meshes:
        _check(type(mesh) is dict and type(mesh.get("primitives")) is list
               and len(mesh["primitives"]) == 1, "GLB_MESH")
        p = mesh["primitives"][0]
        _check(type(p) is dict and _uint(p.get("mode", 4)) and p.get("mode", 4) == 4
               and type(p.get("attributes")) is dict and "POSITION" in p["attributes"],
               "GLB_PRIMITIVE")
        attrs = {k: _lookup(layouts, i) for k, i in p["attributes"].items()}
        pos = attrs["POSITION"]
        ind = _lookup(layouts, p.get("indices"))
        _expect(pos, "VEC3", (5126,))
        _expect(ind, "SCALAR", (5123,))
        n, m = pos.accessor["count"], ind.accessor["count"]
        vertices += n
        indices += m
        _check(vertices <= 50_000 and indices <= 150_000, "GLB_LIMIT")
        _check(not ind.strided and ind.target != 34962 and m % 3 == 0, "GLB_INDICES")
        for name, attr in attrs.items():
            _check(type(name) is str and attr.accessor["count"] == n and attr.target != 34963
                   and attr.start % 4 == attr.accessor.get("byteOffset", 0) % 4 == 0
                   and attr.step % 4 == 0, "GLB_ATTRIBUTE")
        points = _positions(pos, binary)
        order = [i for i, in ind.rows(binary, "H")]
        _check(max(order) < n, "GLB_INDEX_RANGE")
        _bounds(ind.accessor, "min", [min(order)])
        _bounds(ind.accessor, "max", [max(order)])
        invalid = sum(_degenerate(points[order[i]], points[order[i+1]], points[order[i+2]])
                      for i in range(0, m, 3))
        _check(invalid < m // 3, "GLB_NO_FACE")
        degenerate += invalid
        _skin(attrs, joints, binary)
    return dict(meshes=len(meshes), primitives=len(meshes), vertices=vertices, indices=indices,
                triangles=indices // 3, degenerate=degenerate,
                skinned=vertices if joints else 0, joints=joints)
