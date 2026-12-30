"""Anonymous in-memory material, sampler and stream fixtures. No image payloads."""

from copy import deepcopy
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb_surface as module  # noqa: E402
from helmet_glb_graph import graph  # noqa: E402
from helmet_glb_mesh import geometry  # noqa: E402
from helmet_glb_mesh_test import model  # noqa: E402
from helmet_glb_motion import motion  # noqa: E402


def append(doc, data, attr, row, pad=False):
    primitive = doc["meshes"][0]["primitives"][0]
    data += bytes(-len(data) % 4)
    code = struct.pack(f"<{len(row)}f", *row)
    # Unread view prefix and interleaving are NaNs, including the gap before vertex 3.
    gap = b"\xff"*4 if pad else b""
    raw = b"\xff"*4 + gap.join([code]*3)
    view = dict(buffer=0, byteOffset=len(data), byteLength=len(raw), target=34962)
    if pad:
        view["byteStride"] = len(code)+4
    primitive["attributes"][attr] = len(doc["accessors"])
    doc["accessors"].append(dict(type=f"VEC{len(row)}", componentType=5126, count=3,
                                 byteOffset=4, bufferView=len(doc["bufferViews"])))
    doc["bufferViews"].append(view)
    return data + raw


def sample():
    doc, data = model()
    data = append(doc, data, "NORMAL", (0, 0, 1))
    data = append(doc, data, "TEXCOORD_0", (-2, 3), True)
    doc["accessors"][3].update(min=[-2, 3], max=[-2, 3])
    doc["meshes"][0]["primitives"][0]["material"] = 0
    doc.update(scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
               images=[{}, {}, {}], textures=[dict(source=i, sampler=0) for i in range(3)],
               samplers=[dict(magFilter=9729, minFilter=9987)],
               materials=[dict(name="private_label", doubleSided=True,
                               normalTexture=dict(index=2),
                               pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),
                                                        metallicRoughnessTexture=dict(index=1)))])
    return doc, data


class Surface(unittest.TestCase):
    def reject(self, doc, data, code="[A-Z_]+"):
        with self.assertRaisesRegex(ValueError, "^GLB_" + code + "$"):
            module.surface(doc, data)

    def bad_fields(self, get, changes):
        for key, value in changes:
            with self.subTest(key=key, value=value):
                d, b = sample()
                get(d)[key] = value
                self.reject(d, b)

    def test_three_texture_slots_one_sampler_full_receipt(self):
        d, b = sample()
        before = deepcopy(d)
        graph(d)
        geometry(d, b)
        motion(d, b)
        actual = module.surface(d, b)
        self.assertEqual(d, before)
        self.assertTrue(all(type(n) is int for n in actual.values()))
        self.assertEqual(actual, dict(materials=1, usedMaterials=1, defaultPrimitives=0,
                         texturedPrimitives=1, textures=3, samplers=1, baseColorSlots=1,
                         metallicRoughnessSlots=1, normalSlots=1, occlusionSlots=0, emissiveSlots=0,
                         opaqueMaterials=1, maskMaterials=0, blendMaterials=0, doubleSided=1,
                         uvSets=1, uvVertices=3, normalVertices=3, usedTextures=3, usedImages=3))

    def test_plain_materials_and_implicit_default(self):
        d, b = model()
        self.assertEqual(module.surface(d, b)["defaultPrimitives"], 1)
        b = append(d, b, "NORMAL", (0, 1, 0))
        d["materials"] = [dict(pbrMetallicRoughness=dict(
            baseColorFactor=[i/8, 0.3, 0, 1], metallicFactor=0, roughnessFactor=1)) for i in range(9)]
        d["meshes"] = [deepcopy(d["meshes"][0]) for _ in range(17)]
        for i, mesh in enumerate(d["meshes"]):
            mesh["primitives"][0]["material"] = i % 9
        r = module.surface(d, b)
        self.assertEqual((r["materials"], r["usedMaterials"], r["opaqueMaterials"]), (9, 9, 9))
        self.assertEqual((r["normalVertices"], sum(r.values())), (51, 78))

    def test_shared_and_declared_but_unused_textures(self):
        d, b = sample()
        d["meshes"] *= 2
        d["materials"].append(dict(alphaMode="BLEND", emissiveTexture=dict(index=3)))
        d["materials"][0].update(alphaMode="MASK", alphaCutoff=1.1,
                                 occlusionTexture=dict(index=0, strength=0))
        d["materials"][0]["normalTexture"]["scale"] = -1
        d["textures"][2] = dict(source=1)
        d["textures"].append(dict(source=2))
        r = module.surface(d, b)
        self.assertEqual((r["usedMaterials"], r["usedTextures"], r["usedImages"]), (1, 3, 2))
        self.assertEqual((r["textures"], r["texturedPrimitives"], r["uvVertices"]), (4, 2, 6))
        self.assertEqual((r["maskMaterials"], r["blendMaterials"], r["emissiveSlots"]), (1, 1, 1))
        self.assertEqual((r["occlusionSlots"], r["baseColorSlots"]), (1, 1))

    def test_strict_indices_and_wrong_record_shapes(self):
        for bad in (True, -1, 1.0, {}, [], None, 8):
            self.bad_fields(lambda d: d["textures"][0], [("source", bad), ("sampler", bad)])
            self.bad_fields(lambda d: d["meshes"][0]["primitives"][0], [("material", bad)])
            self.bad_fields(lambda d: d["materials"][0]["normalTexture"],
                            [("index", bad), ("texCoord", bad)])
        self.bad_fields(lambda d: d, [(k, {}) for k in ("images", "samplers", "materials", "textures")])
        self.bad_fields(lambda d: d["textures"][0], [("uri", "unknown")])
        self.bad_fields(lambda d: d["materials"][0], [("baseColorTexture", {}), ("name", 9)])

    def test_sampler_enum_domains(self):
        self.bad_fields(lambda d: d["samplers"][0],
                        [("magFilter", 9984), ("minFilter", 9728.0), ("minFilter", 9988),
                         ("wrapT", 33072), ("wrapS", False), ("wrapR", 33071)])
        d, b = sample()
        for value in (9728, 9729, 9984, 9985, 9986, 9987):
            d["samplers"][0] = dict(magFilter=9728, minFilter=value, wrapS=33071, wrapT=33648)
            module.surface(d, b)

    def test_material_parameter_domains(self):
        self.bad_fields(lambda d: d["materials"][0],
                        [("doubleSided", 1), ("alphaMode", "mask"), ("alphaCutoff", 0),
                         ("emissiveFactor", [0.1]*4), ("emissiveFactor", [1, 1, -0.1]),
                         ("occlusionTexture", dict(index=1, strength=2)),
                         ("emissiveTexture", dict(index=1, scale=1)),
                         ("normalTexture", dict(index=1, strength=1)),
                         ("normalTexture", dict(index=1, scale=float("inf")))])
        self.bad_fields(lambda d: d["materials"][0]["pbrMetallicRoughness"],
                        [("metallicFactor", 2), ("roughnessFactor", float("nan")),
                         ("baseColorFactor", [1]*3), ("baseColorFactor", [0, 0, False, 1]),
                         ("baseColorFactor", [0, 0, 0, 10**400]), ("roughness", 0.5)])

    def test_uv_set_must_exist_on_every_using_primitive(self):
        d, b = sample()
        d["materials"][0]["normalTexture"]["texCoord"] = 1
        self.reject(d, b, "TEXCOORD")
        b = append(d, b, "TEXCOORD_1", (0, 1))
        self.assertEqual(module.surface(d, b)["uvVertices"], 6)
        d["meshes"].append(deepcopy(d["meshes"][0]))
        del d["meshes"][1]["primitives"][0]["attributes"]["TEXCOORD_1"]
        self.reject(d, b, "TEXCOORD")

    def test_vertex_layout_and_stream_domain(self):
        self.bad_fields(lambda d: d["accessors"][3], [("type", "VEC3"), ("count", 2),
                         ("componentType", 5123), ("max", [1, 3]), ("byteOffset", 8)])
        self.bad_fields(lambda d: d["meshes"][0]["primitives"][0]["attributes"],
                        [("TEXCOORD_01", 3), ("TEXCOORD_2", 3), ("UV", 3)])
        d, b = sample()
        for i, bad in [(2, 0.5), (2, float("nan")), (3, float("inf")), (3, float("nan"))]:
            raw = bytearray(b)
            struct.pack_into("<f", raw, d["bufferViews"][i]["byteOffset"]+4, bad)
            self.reject(d, bytes(raw))
        with patch.object(module, "MAX_FLOATS", 14):
            self.reject(d, b, "SURFACE_LIMIT")

    def test_vertex_colors_and_tangent_handedness(self):
        d, b = sample()
        b = append(d, b, "COLOR_0", (0, 0.5, 1))
        b = append(d, b, "TANGENT", (0, 1, 0, -1))
        module.surface(d, b)
        self.reject(d, b[:-4] + bytes(4), "TANGENT")
        b = append(d, b, "COLOR_1", (0, 0.5, 1, 2))
        self.reject(d, b, "COLOR")


if __name__ == "__main__":
    unittest.main()
