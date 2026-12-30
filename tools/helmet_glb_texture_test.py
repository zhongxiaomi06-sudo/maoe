"""Independent receipts and isolated bitmap decoding. Synthetic models and swatches only."""

import asyncio
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb as glb  # noqa: E402
import helmet_glb_texture as texture  # noqa: E402
from helmet_collection_fixture import _png  # noqa: E402
from helmet_glb_test import canonical, digest, request, triangle  # noqa: E402


def model():
    blob, profile = triangle()
    end = 20 + profile["jsonBytes"]
    doc = json.loads(blob[20:end])
    data = bytearray(blob[end+8:])

    def append(raw):
        data.extend(bytes(-len(data) % 4))
        doc["bufferViews"].append(dict(buffer=0, byteOffset=len(data), byteLength=len(raw)))
        data.extend(raw)
        return len(doc["bufferViews"])-1

    uv = append(struct.pack("<6f", 0, 0, 1, 0, 0, 1))
    doc["accessors"].append(dict(type="VEC2", count=3, bufferView=uv, componentType=5126))
    p = doc["meshes"][0]["primitives"][0]
    p["attributes"]["TEXCOORD_0"] = 2
    p["material"] = 0
    doc["materials"] = [dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),
                             metallicRoughnessTexture=dict(index=1)), emissiveTexture=dict(index=2))]
    doc["textures"] = [dict(source=j) for j in range(3)]
    doc["images"] = [dict(bufferView=append(_png(rgb)), mimeType="image/png")
                     for rgb in ("ae5480", "320111", "61fa82")]
    doc["buffers"][0]["byteLength"] = len(data)
    text = canonical(doc)
    text += b" " * (-len(text) % 4)
    data.extend(bytes(-len(data) % 4))
    blob = (struct.pack("<4sIII4s", b"glTF", 2, 28+len(text)+len(data), len(text), b"JSON") +
            text + struct.pack("<I4s", len(data), b"BIN\0") + data)
    profile.update(bytes=len(blob), jsonBytes=len(text), binBytes=len(data), images=3,
                   views=6, accessors=3)
    return blob, profile


class TextureTests(unittest.TestCase):
    def setUp(self):
        one, two = model(), triangle(2)
        self.enterContext(patch.object(glb, "PROFILES", (one[1], two[1])))
        self.req = request([one[0], two[0]])
        self.req["geometryProof"] = glb.verify(self.req)["proof"]
        self.motion = glb.verify(self.req)
        self.req["motionProof"] = self.motion["motionProof"]

    def test_ordered_surface_proof_and_historical_inputs(self):
        out = glb.verify(self.req)
        images = out["images"]
        self.assertEqual(list(map(len, images)), [3, 0])
        self.assertEqual(out["surfaces"][0]["usedImages"], 3)
        self.assertEqual(out["surfaces"][1]["usedImages"], 0)
        stamp = digest(canonical(["scene-glb-surface", 1, self.req["motionProof"],
                                  out["surfaces"], images]))
        self.assertEqual(out, dict(self.motion, surfaces=out["surfaces"], images=images,
                                   surfaceProof=stamp))
        self.assertEqual(glb.verify({k: v for k, v in self.req.items() if k != "motionProof"}),
                         self.motion)

    def test_decode_is_explicit_and_bound(self):
        proof = glb.verify(self.req)["surfaceProof"]
        bad = [dict(motionProof="0"*64), dict(textureProbe=True),
               dict(surfaceProof=proof), dict(surfaceProof=proof, textureProbe=1),
               dict(surfaceProof="0"*64, textureProbe=True)]
        with patch.object(texture, "observe", side_effect=AssertionError) as observe:
            for extra in bad:
                with self.subTest(fields=list(extra)), self.assertRaises(ValueError):
                    glb.verify(dict(self.req, **extra))
            observe.assert_not_called()
        with self.assertRaisesRegex(ValueError, "GLB_TEXTURE_PROFILE"):
            glb.verify(dict(self.req, surfaceProof=proof, textureProbe=True))

    def test_three_images_no_scene(self):
        req = dict(self.req, surfaceProof=glb.verify(self.req)["surfaceProof"], textureProbe=True)

        def swatch_input(groups):
            self.assertEqual([len(g) for g in groups], [3, 0])
            return groups[0]

        with patch.object(texture, "_input", swatch_input):
            out = glb.verify(req)
        sample = dict(decoded=3, drawn=3, bitmapsClosed=3, closed=True, requests=4, workers=0,
                      sceneLoaded=False)
        self.assertEqual(out["status"], "observed")
        self.assertEqual(out["textureProbe"], sample)
        self.assertFalse(out["executed"] or out["accepted"])
        self.assertEqual(out["textureProof"], digest(canonical(
            ["scene-glb-texture", 1, req["surfaceProof"], sample])))

    def test_reject_bad_image_and_wrong_raster_extent(self):
        async def check():
            async with texture.desktop._browser(raster_2d=True) as browser:
                for raw, code in ((b"not-a-png", "DECODE"), (_png("7ce170"), "RASTER")):
                    rows = [(dict(png=True, width=17, height=16), raw)]*3
                    with self.assertRaisesRegex(ValueError, "GLB_TEXTURE_"+code):
                        await texture._drive(browser, rows)
        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
