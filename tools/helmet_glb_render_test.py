"""Test the model-only page and prior receipt bindings with generated tetrahedra."""

import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb as glb  # noqa: E402
import helmet_glb_library as library  # noqa: E402
import helmet_glb_render as render  # noqa: E402
import helmet_glb_sample as sample  # noqa: E402
import helmet_glb_texture as texture  # noqa: E402
import helmet_glb_texture_test as texture_tests  # noqa: E402
from helmet_glb_test import canonical, digest, request, triangle  # noqa: E402


def expected():
    return [dict(meshes=1, skinnedMeshes=i, joints=i, tracks=1, clips=1) for i in (1, 0)]


def observed():
    return dict(models=[dict(r, samples=4, movingClips=1, visibleClips=1, minPixels=22, maxPixels=24)
                        for r in expected()], bitmapsClosed=1, blobsRevoked=1, disposed=True)


class RenderTests(unittest.TestCase):
    def test_each_pose_has_real_geometry_and_pixels(self):
        files, _ = library.read_library()
        data = [sample.sample(), sample.sample(skinned=False)]
        images = [[dict(png=True, bytes=len(sample._texture()), width=8, height=8)], []]
        evidence = render.observe(files, data, images, expected())
        self.assertEqual(evidence["requests"], 7)
        self.assertEqual(evidence["bitmapsClosed"], 1)
        self.assertEqual(evidence["blobsRevoked"], 1)
        self.assertTrue(evidence["closed"] and evidence["disposed"])
        for row in evidence["models"]:
            self.assertEqual((row["movingClips"], row["visibleClips"], row["samples"]), (1, 1, 4))
            self.assertGreater(row["minPixels"], 500)

    def test_static_geometry_is_not_claimed_as_motion(self):
        files, _ = library.read_library()
        body = bytearray(sample.sample(skinned=False))
        size = struct.unpack_from("<I", body, 12)[0]
        doc = json.loads(body[20:20+size])
        idx = doc["animations"][0]["samplers"][0]["output"]
        view = doc["bufferViews"][doc["accessors"][idx]["bufferView"]]
        start = 28+size+view["byteOffset"]
        body[start:start+view["byteLength"]] = bytes(view["byteLength"])
        evidence = render.observe(files, [bytes(body), bytes(body)], [[], []], [expected()[1]]*2)
        for row in evidence["models"]:
            self.assertEqual((row["movingClips"], row["visibleClips"]), (0, 0))
            self.assertGreater(row["minPixels"], 500)
            self.assertEqual(row["minPixels"], row["maxPixels"])

    def test_wrong_bitmap_shape_fails(self):
        files, _ = library.read_library()
        with self.assertRaisesRegex(ValueError, "GLB_POSE_TEXTURE"):
            render.observe(files, [sample.sample(), sample.sample(skinned=False)],
                           [[dict(png=True, bytes=len(sample._texture()), width=7, height=8)], []],
                           expected())

    def test_partial_receipts_do_not_count(self):
        for patch_row in ({"samples": 2}, {"visibleClips": 2}, {"tracks": True}, {"movingClips": -1},
                          {"minPixels": 0}, {"minPixels": 25}, {"maxPixels": 65536},
                          {"joints": 0}, {"meshes": 2}, {"extras": 1}):
            bad = observed()
            bad["models"][0].update(patch_row)
            with self.assertRaisesRegex(ValueError, "GLB_POSE_RESULT"):
                render._checked(bad, expected(), 1)
        for changes in ({"bitmapsClosed": True}, {"blobsRevoked": 0}, {"disposed": False},
                        {"models": []}, {"pixels": "bad"}):
            with self.assertRaisesRegex(ValueError, "GLB_POSE_RESULT"):
                render._checked(dict(observed(), **changes), expected(), 1)

    def test_reject_wrong_modules_and_unexpected_exception(self):
        with self.assertRaisesRegex(ValueError, "GLB_POSE_POLICY"):
            render.observe({"extra": b""}, [], [], [])
        with self.assertRaisesRegex(ValueError, "GLB_POSE_POLICY"):
            render._checked({"error": "untrusted detail"}, [], 0)


class BindingTests(unittest.TestCase):
    def setUp(self):
        one, two = texture_tests.model(), triangle(2)
        self.enterContext(patch.object(glb, "PROFILES", (one[1], two[1])))
        fields = request([one[0], two[0]])
        fields["geometryProof"] = glb.verify(fields)["proof"]
        fields["motionProof"] = glb.verify(fields)["motionProof"]
        fields["surfaceProof"] = glb.verify(fields)["surfaceProof"]
        fields["textureProof"] = digest(canonical(
            ["scene-glb-texture", 1, fields["surfaceProof"], texture.receipt()]))
        self.req = dict(fields, poseProbe=True)

    def test_binding_before_render(self):
        with patch.object(render, "observe", side_effect=AssertionError) as run:
            with self.assertRaisesRegex(ValueError, "GLB_TEXTURE_PROFILE"):
                glb.verify(self.req)
            with patch.object(texture, "_input"):
                for changes in (dict(poseProbe=1), dict(textureProbe=True),
                                dict(surfaceProof="1"*64), dict(textureProof="2"*64),
                                dict(textureProof=True), dict(libraryProof="1"*64)):
                    with self.assertRaises(ValueError):
                        glb.verify(dict(self.req, **changes))
                for key in ("motionProof", "geometryProof", "textureProof", "surfaceProof", "poseProbe"):
                    with self.assertRaises(ValueError):
                        glb.verify({k: v for k, v in self.req.items() if k != key})
                run.assert_not_called()

    def test_independent_proof_and_no_second_texture_observation(self):
        result = render._checked(observed(), expected(), 1)
        with patch.object(texture, "_input"), patch.object(texture, "observe", side_effect=AssertionError), \
                patch.object(render, "observe", return_value=result) as run:
            out = glb.verify(self.req)
        run.assert_called_once()
        self.assertEqual(out["status"], "observed")
        self.assertFalse(out["executed"] or out["accepted"])
        self.assertNotIn("textureProbe", out)
        self.assertEqual(out["poseProbe"], result)
        self.assertEqual(out["poseProof"], digest(canonical(
            ["scene-glb-pose", 1, self.req["textureProof"], library.read_library()[1], result])))


if __name__ == "__main__":
    unittest.main()
