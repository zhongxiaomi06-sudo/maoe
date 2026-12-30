"""A disposable world and a private, post-termination diagnostic camera."""

import asyncio
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density_test as d  # noqa: E402
import helmet_landscape_probe as view  # noqa: E402

h, terrain = d.h, d.t


def phase():
    return view.Phase(d.app.density.Phase(d.SPEC))


class Limits(unittest.TestCase):
    def test_projection(self):
        a = b"return Object.freeze({Group:__maoeLinkTable[2].Group,"
        old = dict(host=a, mesh=b"a", detail=b"b")
        new = view.link(old)
        self.assertEqual(old["host"], a)
        self.assertEqual(new["host"].splitlines()[-1], a)
        for k in ("mesh", "detail"):
            self.assertIs(old[k], new[k])
        for bad in (b"", a+a, new["host"]):
            with self.assertRaisesRegex(ValueError, "LANDSCAPE_API"):
                view.link(dict(old, host=bad))
        for bad in (None, True, view, d.app.density.Phase):
            with self.assertRaisesRegex(ValueError, "LANDSCAPE_INPUT"):
                view.Phase(bad)

    def test_old_phase_does_not_receive_render_access(self):
        p = phase()
        old = p.prior
        self.assertNotEqual(old.observer_digest(), p.observer_digest())
        f = d.prior.fixture
        for mode in (False, True, old, p):
            init = terrain.probe._prepare(f.SCRIPTS, h.fingerprint(f.SCRIPTS), f.ROLES,
                                          "0"*48, terrain.probe._phase(mode).observer_digest(),
                                          ground=mode)[0]
            self.assertIn('pin(HTMLCanvasElement.prototype,"getContext")', init)
            self.assertEqual("__maoeTerrainView" in init, mode is p)
            self.assertEqual("originalContext" in init, mode is p)
            self.assertEqual("WebGPURenderer" in init, mode is p)

    def test_bad_image_cannot_be_retried(self):
        p = phase()
        payload = [dict(width=1, height=2, meshes=1, triangles=1, pixels=1,
                        colors=2, png="data:image/png;base64,AAA=")] * 2
        page = AsyncMock()
        page.evaluate.return_value = payload
        with self.assertRaisesRegex(ValueError, "LANDSCAPE_IMAGE"):
            asyncio.run(p.capture(page))
        self.assertFalse(p.pictures)
        with self.assertRaisesRegex(ValueError, "LANDSCAPE_ORDER"):
            asyncio.run(p.capture(page))
        page.evaluate.assert_awaited_once()


@unittest.skipUnless(d.prior.fixture.LIB, "requires the pinned library")
class Browser(unittest.TestCase):
    def test_draw_after_termination(self):
        source = d.prior.fixture.Offline
        source.setUpClass()
        scripts = d.app.ground.ground.link(source.scripts)
        anchor = b"class Space {"
        self.assertEqual(scripts["host"].count(anchor), 1)
        fixture = b"""class Field {
            query(x,y,z,i,j,k,d) {
                if (this.used || x!==2.5 || y!==145.25 || z!==4.5 ||
                    i!==0 || j!==-1 || k!==0 || d!==3.5) throw 1;
                this.used=true;
                return 1.625;
            }
        }
        class Space { grid=new Field();"""
        scripts["host"] = scripts["host"].replace(anchor, fixture)
        p = phase()
        current = view.link(scripts)
        sample = asyncio.run(terrain.probe.run(current, h.fingerprint(current), source.roles,
                                               source.point, p.observer_digest(), ground=p))
        self.assertNotIn("base64", json.dumps(sample))
        self.assertTrue(sample["closed"] and sample["ready"])
        self.assertEqual(sample["density"], d.GOOD)
        self.assertEqual(sample["contact"], dict(d.prior.CONTACT, above=False))
        for row, blob, size in zip(sample["frames"], p.pictures, view.VIEWS, strict=True):
            self.assertEqual(row["sha256"], view.frame(blob, size))
            self.assertEqual(row["meshes"], sample["visible"])
            self.assertEqual(row["triangles"], sample["triangles"])
        for patch in (dict(width=True), dict(height=0), dict(pixels=False), dict(colors=1),
                      dict(meshes=0), dict(triangles=sample["triangles"]+1), dict(unknown=1)):
            bad = dict(sample, frames=[dict(sample["frames"][0], **patch), sample["frames"][1]])
            with self.assertRaisesRegex(ValueError, "LANDSCAPE_SAMPLE"):
                p.validate(bad)


if __name__ == "__main__":
    unittest.main()
