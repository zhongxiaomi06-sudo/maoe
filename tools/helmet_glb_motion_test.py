"""Synthetic, memory-only GLB motion receipts and malformed numeric data."""

import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb as glb  # noqa: E402
import helmet_glb_motion as curves  # noqa: E402
from helmet_glb_test import canonical, digest, request, triangle  # noqa: E402


def animated(mutate=None):
    blob, profile = triangle()
    end = 20 + profile["jsonBytes"]
    doc = json.loads(blob[20:end])
    data = bytearray(blob[end+8:])

    def add(shape, rows):
        # Both offsets matter. Reading from the view start would see a NaN.
        payload = b"".join(struct.pack(f"<{len(row)}f", *row) for row in rows)
        i = len(doc["accessors"])
        doc["bufferViews"].append(dict(buffer=0, byteOffset=len(data),
                                       byteLength=4 + len(payload)))
        data.extend(b"\xff" * 4 + payload)
        doc["accessors"].append(dict(bufferView=i, byteOffset=4, componentType=5126,
                                     type=shape, count=len(rows)))
        return i

    def channel(index, node, path):
        return dict(sampler=index, target=dict(node=node, path=path))

    matrix = add("MAT4", [[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 7, 8, 9, 1]])
    slots = add("VEC4", [[0, 0, 0, 0]] * 3)
    doc["accessors"][slots]["componentType"] = 5121
    weights = add("VEC4", [[0, 0, 1, 0]] * 3)
    doc["meshes"][0]["primitives"][0]["attributes"].update(JOINTS_0=slots, WEIGHTS_0=weights)
    doc.update(nodes=[dict(mesh=0, skin=0, children=[1]), dict(rotation=[0, 0, 0, -1])],
               skins=[dict(joints=[1], inverseBindMatrices=matrix)])
    times = add("SCALAR", [[0], [0.5]])
    doc["accessors"][times].update(min=[0], max=[0.5])
    vectors = add("VEC3", [[1, 2, 3], [4, 5, 6]])
    quats = add("VEC4", [[0, 0, 1, 0], [0, 0, 0, 1.00005]])
    cubic = add("VEC4", [[0, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 7]] * 2)
    doc["animations"] = [
        dict(name="private_example", samplers=[
            dict(input=times, output=vectors),
            dict(input=times, output=quats, interpolation="STEP")],
            channels=[channel(0, 0, "scale"), channel(0, 1, "translation"),
                      channel(1, 0, "rotation")]),
        dict(samplers=[dict(input=times, output=cubic, interpolation="CUBICSPLINE")],
             channels=[channel(0, 1, "rotation")])]
    doc["buffers"][0]["byteLength"] = len(data)

    def put(index, offset, value):
        start = doc["bufferViews"][index]["byteOffset"] + 4
        struct.pack_into("<f", data, start + offset * 4, value)

    if mutate:
        mutate(doc, put)
    text = canonical(doc)
    text += b" " * (-len(text) % 4)
    result = (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(data), len(text), b"JSON")
              + text + struct.pack("<I4s", len(data), b"BIN\0") + data)
    profile.update(bytes=len(result), jsonBytes=len(text), binBytes=len(data), nodes=2,
                   views=9, accessors=9, skins=1, joints=1, channels=4)
    return result, profile


class Motion(unittest.TestCase):
    def pair(self, mutate=None, *, second=False):
        one, two = animated(mutate), triangle(2)
        if second:
            one, two = two, one
        self.enterContext(patch.object(glb, "PROFILES", (one[1], two[1])))
        return request([one[0], two[0]])

    def reject(self, mutate, code):
        req = self.pair(mutate)
        # Matching bytes, profiles and old proof, including motion-only errors.
        req["geometryProof"] = glb.verify(req)["proof"]
        with self.assertRaisesRegex(ValueError, "^" + code + "$"):
            glb.verify(req)

    def test_extended_receipt_sharing_time_axes_and_samplers(self):
        req = self.pair()
        old = glb.verify(req)
        new = glb.verify(dict(req, geometryProof=old["proof"]))
        stats = dict(animations=2, samplers=3, translationChannels=1, rotationChannels=2,
                     scaleChannels=1, linearSamplers=1, stepSamplers=1, cubicSamplers=1,
                     keyframes=6, rotationKeys=4, tangentVectors=4, initialRotations=1,
                     inverseBindMatrices=1)
        expected = [stats, dict.fromkeys(stats, 0)]
        proof = digest(canonical(["scene-glb-motion", 1, old["proof"], expected]))
        self.assertEqual(new, dict(old, motion=expected, motionProof=proof))
        self.assertEqual(glb.verify(req), old)
        self.assertNotIn(b"private_example", canonical(new))

    def test_both_models_examined_in_order(self):
        req = self.pair(lambda d, put: put(7, 7, 0), second=True)
        req["geometryProof"] = glb.verify(req)["proof"]
        with self.assertRaisesRegex(ValueError, "^GLB_QUATERNION$"):
            glb.verify(req)

    def test_geometry_proof_must_match_before_motion(self):
        req = self.pair()
        with patch.object(glb, "motion") as read:
            for proof in (None, False, [], 0, "x", "A"*64, "0"*64):
                with self.subTest(proof=proof), self.assertRaisesRegex(ValueError, "GLB_GEOMETRY_PROOF"):
                    glb.verify(dict(req, geometryProof=proof))
            with self.assertRaisesRegex(ValueError, "GLB_INPUT"):
                glb.verify(dict(req, geometryProof=glb.verify(req)["proof"], extra=True))
            read.assert_not_called()

    def test_nonfinite_floats_in_each_motion_role_including_cubic_tangents(self):
        for index, component in ((2, 12), (5, 0), (6, 5), (7, 3), (8, 0), (8, 6), (8, 23)):
            for bad in (float("inf"), float("nan")):
                with self.subTest(index=index, component=component, bad=bad):
                    self.reject(lambda d, put: put(index, component, bad), "GLB_MOTION_NUMBER")

    def test_times_negative_equal_and_decreasing(self):
        for first in (-0.1, 0.5, 0.75):
            with self.subTest(first=first):
                self.reject(lambda d, put: put(5, 0, first), "GLB_TIME")

    def test_time_vector_and_cubic_bounds(self):
        for index, bound in ((5, [1]), (6, [4, 5, 7]), (8, [0, 0, 1, 1])):
            with self.subTest(index=index):
                self.reject(lambda d, _: d["accessors"][index].update(max=bound), "GLB_BOUNDS")

    def test_rotation_magnitude_initial_step_and_cubic_value(self):
        for value in (0, 0.999, 1.001):
            with self.subTest(value=value):
                self.reject(lambda d, _: d["nodes"][1].update(rotation=[0, 0, 0, value]),
                            "GLB_QUATERNION")
                self.reject(lambda d, put: put(7, 7, value), "GLB_QUATERNION")
                self.reject(lambda d, put: put(8, 18, value), "GLB_QUATERNION")

    def test_inverse_bind_affine_row(self):
        for component in (3, 7, 11, 15):
            with self.subTest(component=component):
                self.reject(lambda d, put: put(2, component, 2), "GLB_BIND_ROW")

    def test_malformed_layout_still_rejected_before_proof(self):
        for index in (2, 5, 6, 7, 8):
            req = self.pair(lambda d, _: d["accessors"][index].update(byteOffset=8))
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "GLB_ACCESSOR_RANGE"):
                glb.verify(dict(req, geometryProof="0" * 64))

    def test_budget_is_cumulative_including_duplicate_axis_and_tangents(self):
        req = self.pair()
        req["geometryProof"] = glb.verify(req)["proof"]
        # 16 matrix, 6 timestamps, 6 vector, 8 step, 24 cubic floats.
        with patch.object(curves, "MAX_FLOATS", 60):
            self.assertEqual(glb.verify(req)["motion"][0]["keyframes"], 6)
        with patch.object(curves, "MAX_FLOATS", 59), self.assertRaisesRegex(
                ValueError, "GLB_MOTION_LIMIT"):
            glb.verify(req)

    def test_orphan_sampler_cannot_hide_data(self):
        self.reject(lambda d, _: d["animations"][0]["samplers"].append(dict(input=5, output=6)),
                    "GLB_UNUSED_SAMPLER")

    def test_cubic_interpolation_needs_two_keys(self):
        def mutate(d, _):
            for i, n in ((5, 1), (6, 1), (7, 1), (8, 3)):
                d["accessors"][i]["count"] = n
            d["accessors"][5]["max"] = [0]
        self.reject(mutate, "GLB_ANIMATION_COUNT")


if __name__ == "__main__":
    unittest.main()
