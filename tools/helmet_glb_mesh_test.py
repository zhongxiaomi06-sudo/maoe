"""In-memory GLB geometry fixtures. No project or renderer required."""

from copy import deepcopy
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_glb_mesh import geometry  # noqa: E402


POINTS = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]


def model(points=POINTS, order=(0, 1, 2), *, stride=None, skin=None, slot=1,
          weights=(0.3, 0.7, 0, 0)):
    attrs = {"POSITION": 0}
    primitive = dict(indices=1, attributes=attrs)
    doc = dict(meshes=[dict(primitives=[primitive])], bufferViews=[], accessors=[])
    data = bytearray(b"head")

    def append(blob, kind, component, count, offset=0, **extras):
        data.extend(bytes(-len(data) % 4))
        doc["bufferViews"].append(dict(buffer=0, byteOffset=len(data),
                                       byteLength=len(blob), **extras))
        doc["accessors"].append(dict(type=kind, componentType=component, count=count,
                                     byteOffset=offset, bufferView=len(doc["bufferViews"])-1))
        data.extend(blob)

    positions = (bytes((stride or 12) - 12)).join(struct.pack("<fff", *p) for p in points)
    options = {"byteStride": stride} if stride else {}
    append(b"skip" + positions, "VEC3", 5126, len(points), 4, target=34962, **options)
    append(b"xx" + struct.pack(f"<{len(order)}H", *order), "SCALAR", 5123, len(order),
           2, target=34963)
    if skin:
        doc["skins"] = [dict(joints=[2, 4])]
        attrs.update(JOINTS_0=2, WEIGHTS_0=3)
        fmt = "<4B" if skin == 5121 else "<4H"
        append(struct.pack(fmt, 0, 1, 0, slot) * len(points), "VEC4", skin, len(points))
        append(struct.pack("<4f", *weights) * len(points), "VEC4", 5126, len(points))
    return doc, bytes(data)


class Mesh(unittest.TestCase):
    def reject(self, doc, binary, code="[A-Z_]+"):
        with self.assertRaisesRegex(ValueError, "^GLB_" + code + "$"):
            geometry(doc, binary)

    def test_offsets_stride_bounds_and_counts(self):
        for step in (None, 12, 16, 252):
            d, b = model(points=[(0, 0, 0), (0.1, 0, 0), (0, 1, 0)],
                         order=(0, 1, 2, 2, 2, 1), stride=step)
            d["accessors"][0].update(min=[0, 0, 0], max=[0.1, 1, 0])
            d["accessors"][1].update(min=[0], max=[2])
            d["meshes"][0]["primitives"][0]["mode"] = 4
            d["meshes"] *= 2
            before = deepcopy(d)
            result = geometry(d, b)
            self.assertEqual(result, dict(meshes=2, primitives=2, vertices=6, indices=12,
                                          triangles=4, degenerate=2, skinned=0, joints=0))
            self.assertTrue(all(type(v) is int for v in result.values()))
            self.assertEqual(d, before)

    def test_unauthorized_shapes_and_references(self):
        d, b = model()
        p = d["meshes"][0]["primitives"][0]
        for value in (None, False, True, -1, 1.0, 2, [], {}):
            for key in ("POSITION", "indices"):
                obj = p["attributes"] if key == "POSITION" else p
                old, obj[key] = obj[key], value
                self.reject(d, b, "REFERENCE")
                obj[key] = old
        for field, value in (("mode", 5), ("mode", 4.0), ("attributes", {})):
            bad = dict(d, meshes=[dict(primitives=[{**p, field: value}])])
            self.reject(bad, b, "PRIMITIVE")
        for bad in (None, [], [None], [dict(primitives=[])], [dict(primitives=[p, p])]):
            self.reject(dict(d, meshes=bad), b)
        self.reject(d, bytearray(b), "INPUT")
        self.reject({}, b)

    def test_view_and_accessor_limits_include_unused_entries(self):
        d, b = model()
        views, acc = d["bufferViews"], d["accessors"]
        for changes in (dict(buffer=False), dict(buffer=1), dict(byteLength=0),
                        dict(byteOffset=-1), dict(byteOffset=len(b)), dict(target=1),
                        *(dict(byteStride=x) for x in (True, 0, 2, 6, 256))):
            self.reject(dict(d, bufferViews=views + [{**views[0], **changes}]), b)
        for changes in (dict(count=0), dict(count=True), dict(byteOffset=False),
                        dict(byteOffset=2), dict(bufferView=-1), dict(bufferView=True),
                        dict(count=4), dict(componentType=5126.0), dict(type=[]),
                        dict(sparse={}), dict(normalized=True)):
            self.reject(dict(d, accessors=acc + [{**acc[0], **changes}]), b)
        self.reject(d, b[:-1], "VIEW")
        views[0]["byteStride"] = 8
        self.reject(d, b, "STRIDE")
        views[0]["byteStride"] = 12
        views[0]["byteLength"] -= 1
        self.reject(d, b, "ACCESSOR_RANGE")

    def test_unaligned_attribute_or_wrong_target(self):
        d, b = model(skin=5121)
        d["bufferViews"][2]["byteOffset"] -= 1
        self.reject(d, b, "ATTRIBUTE")
        d, b = model()
        d["bufferViews"][1]["target"] = 34962
        self.reject(d, b, "INDICES")
        d, b = model()
        d["accessors"][1]["componentType"] = 5121
        self.reject(d, b, "FORMAT")
        d, b = model()
        d["accessors"][0]["type"] = "VEC2"
        self.reject(d, b, "FORMAT")

    def test_exact_numeric_bounds(self):
        for i, key, decl in ((0, "min", [0, 0]), (0, "max", [1.0000002, 1, 0]),
                             (0, "min", [False, 0, 0]), (0, "max", [1e100, 1, 0]),
                             (0, "max", [10**400, 1, 0]), (1, "max", [3]),
                             (1, "min", [False]), (1, "min", [-1])):
            d, b = model()
            d["accessors"][i][key] = decl
            self.reject(d, b, "BOUNDS")
        for x in (float("nan"), float("inf"), -float("inf")):
            self.reject(*model([(x, 0, 0), *POINTS[1:]]), "COORDINATE")

    def test_indices_and_degenerate_faces(self):
        self.reject(*model(order=(0, 1, 2, 1)), "INDICES")
        self.reject(*model(order=(0, 1, 3)), "INDEX_RANGE")
        self.reject(*model(order=(2, 1, 1)), "NO_FACE")
        self.reject(*model([(x, x, -x) for x in range(3)]), "NO_FACE")
        points = [(2**100, 2**100, 0), (0, 0, 0), (0, 2**-149, 0)]
        self.assertEqual(geometry(*model(points))["degenerate"], 0)
        d, b = model()
        d["meshes"].append(deepcopy(d["meshes"][0]))
        d["meshes"][1]["primitives"][0]["indices"] = 2
        d["accessors"].append(dict(d["accessors"][1], bufferView=2))
        d["bufferViews"].append(dict(d["bufferViews"][1], byteOffset=len(b)))
        self.reject(d, b + bytes(8), "NO_FACE")

    def test_skin_formats_and_mismatches(self):
        for component in (5121, 5123):
            sample = geometry(*model(skin=component))
            self.assertEqual((sample["joints"], sample["skinned"]), (2, 3))
            self.reject(*model(skin=component, slot=2), "SLOT")
            for row in ((0.1, 0.2, 0, 0), (0.5, 0.6, -0.1, 0), (float("nan"), 1, 0, 0)):
                self.reject(*model(skin=component, weights=row), "WEIGHT")
        d, b = model(skin=5123)
        self.reject(dict(d, skins=[]), b, "SKIN")
        self.reject(dict(d, skins=d["skins"] * 2), b, "STRUCTURE")
        self.reject(dict(d, skins=[dict(joints=[0, True])]), b, "SKIN")
        d["accessors"][3]["count"] -= 1
        self.reject(d, b, "ATTRIBUTE")
        del d["meshes"][0]["primitives"][0]["attributes"]["WEIGHTS_0"]
        self.reject(d, b, "SKIN")

    def test_cumulative_limits(self):
        d, b = model(points=POINTS + [(0, 0, 0)] * 24997, order=(0, 1, 2) * 25000)
        d["meshes"] *= 2
        sample = geometry(d, b)
        self.assertEqual((sample["vertices"], sample["indices"]), (50000, 150000))
        for args in (dict(points=POINTS + [(0, 0, 0)] * 24998),
                     dict(order=(0, 1, 2) * 25001)):
            d, b = model(**args)
            d["meshes"] *= 2
            self.reject(d, b, "LIMIT")


if __name__ == "__main__":
    unittest.main()
