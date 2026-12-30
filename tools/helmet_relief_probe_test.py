"""Offline synthetic world, original silhouette and a separate normal-color diagnostic."""

import asyncio
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_landscape_probe_test as old  # noqa: E402
import helmet_relief_probe as relief  # noqa: E402

h, probe = old.h, old.terrain.probe


def phase():
    return relief.Phase(old.phase().prior)


@lru_cache(maxsize=1)
def _source():
    src = old.d.prior.fixture.Offline
    src.setUpClass()
    scripts = relief.link(old.d.app.ground.ground.link(src.scripts))
    anchor = b"class Space {"
    h.check(scripts["host"].count(anchor) == 1)
    scripts["host"] = scripts["host"].replace(anchor, b"""
        class Field {
          query(x,y,z,i,j,k,d) {
            if(this.used||i!==0||j!==-1||k!==0||d!==3.5)throw 1;
            this.used=true;
            return 1.625;
          }
        }
        class Space { grid=new Field();""")
    return scripts, src.roles, src.point


def fixture(mode="ridge"):
    # Modify only this generated fixture, before any buffer is sent. Alternating
    # slopes have opposite normal.x and a 2x vertical world scale.
    scripts, roles, point = _source()
    if mode == "plane":
        return dict(scripts), roles, point
    edits = {
        "ridge": b"""
            const dy=task%2 ? -.5 : .5;
            if(task%2){position[1]+=.5;position[4]+=.5;}
            else position[7]+=.5;
            normal.set([-dy,1,0,-dy,1,0,-dy,1,0]);
        """,
        "zero": b"normal.fill(0);",
        "infinite": b"normal[0]=Infinity;",
        "collapsed": b"position[6]=position[0];position[8]=position[2]+2;",
    }
    marker = b"self.postMessage("
    mesh, host = scripts["mesh"], scripts["host"]
    h.check(mesh.count(marker) == 1)
    new = mesh.replace(marker, edits[mode] + marker)
    digest = h.sha(mesh).encode()
    h.check(host.count(digest) == 1)
    host = host.replace(digest, h.sha(new).encode())
    if mode == "ridge":
        marker = b"world.group.add("
        h.check(host.count(marker) == 2)
        host = host.replace(marker, b"world.group.scale.y=2;world.group.position.y=-arg.y;" + marker)
    return dict(scripts, mesh=new, host=host), roles, point


class Contracts(unittest.TestCase):
    def test_separate_observer_same_bridge(self):
        p, earlier = phase(), old.phase()
        self.assertIs(relief.link, old.view.link)
        self.assertNotEqual(p.observer_digest(), earlier.observer_digest())
        self.assertIs(probe._phase(p), p)
        self.assertTrue(probe._display(p))
        self.assertNotIn(b"Matrix3:extra.Matrix3", earlier._observer())
        self.assertEqual(p._observer().count(b"Matrix3:extra.Matrix3"), 1)
        self.assertNotIn(b"computeVertexNormals", p._observer())
        self.assertEqual(p._observer().count(b"new T.WebGPURenderer("), 1)
        with self.assertRaisesRegex(ValueError, "LANDSCAPE_INPUT"):
            relief.Phase(earlier)


@unittest.skipUnless(old.d.prior.fixture.LIB, "requires the pinned library")
class Browser(unittest.TestCase):
    def observe(self, mode, p):
        scripts, roles, point = fixture(mode)
        result = asyncio.run(probe.run(scripts, h.fingerprint(scripts), roles, point,
                                       p.observer_digest(), ground=p))
        self.assertTrue(result["closed"] and result["ready"])
        for row, image, size in zip(result["frames"], p.pictures, relief.VIEWS, strict=True):
            self.assertEqual(row["sha256"], relief.frame(image, size))
            self.assertEqual(row["meshes"], result["visible"])
            self.assertEqual(row["triangles"], result["triangles"])
        return result["frames"]

    def test_pair(self):
        from PIL import Image, ImageChops

        def pixels(blob):
            with Image.open(BytesIO(blob)) as loaded:
                img = loaded.convert("RGB")
            bg = img.getpixel((0, 0))
            rgb = ImageChops.difference(img, Image.new("RGB", img.size, bg)).split()
            mask = ImageChops.lighter(ImageChops.lighter(*rgb[:2]), rgb[2])
            colors = sorted((n, color) for n, color in img.getcolors(256) if color != bg)
            return mask.point([0]+[255]*255).tobytes(), colors

        for mode in ("plane", "ridge"):
            a, b = old.phase(), phase()
            raw, tinted = self.observe(mode, a), self.observe(mode, b)
            for first, second, white, relief_png in zip(raw, tinted, a.pictures, b.pictures, strict=True):
                for field in ("width", "height", "pixels", "meshes", "triangles"):
                    self.assertEqual(first[field], second[field])
                self.assertEqual(first["colors"], 2)
                mask, _ = pixels(white)
                new_mask, colors = pixels(relief_png)
                self.assertTrue(mask == new_mask)
                self.assertEqual(len(colors), 1 if mode == "plane" else 2)
                self.assertNotEqual(first["sha256"], second["sha256"])
                if mode == "ridge":
                    # Inverse transpose maps (+/-.5,1,0) to (+/-.5,.5,0).
                    # Equal absolute x and y distinguish this from model-matrix
                    # scaling or using untransformed local normals.
                    self.assertGreater(colors[0][0], second["pixels"]*.10)
                    red = sorted(color[0] for _, color in colors)
                    self.assertGreater(red[1]-red[0], 64)
                    self.assertTrue(90 <= red[0] <= 150 and 230 <= red[1] <= 255, red)

    def test_invalid(self):
        for mode, code in (("infinite", "TERRAIN_NUMBER"), ("collapsed", "TERRAIN_FLAT"),
                           ("zero", "LANDSCAPE_MESH")):
            p = phase()
            with self.assertRaisesRegex(ValueError, code):
                self.observe(mode, p)
            self.assertFalse(p.pictures)


if __name__ == "__main__":
    unittest.main()
