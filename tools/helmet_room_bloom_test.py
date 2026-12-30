"""Compare the same synthetic garden before and after the isolated hedge fix."""

import asyncio
from io import BytesIO
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_actions_test as route  # noqa: E402
import helmet_room_bloom as bloom  # noqa: E402
import helmet_room_bloom_fixture as garden  # noqa: E402
import helmet_room_gate as gate  # noqa: E402

actions, fixture = route.actions, route.fixture
_EXPECTED = dict(gate._COUNTS, hedge=1, hedgeDrawn=1)


def _rgb(blob):
    with Image.open(BytesIO(blob)) as image:
        image.load()
        return image.convert("RGB")


def _region(size):
    # Project all eight box corners with the fixture's unmodified 50 degree
    # camera at z=6. Allow one pixel for rasterization at each silhouette edge.
    w, h = size
    focal = h / (2 * math.tan(math.radians(25)))
    left = math.floor(w/2 - 2.5*focal/6.48)-1
    top = math.floor(h/2 - 1.925*focal/6.48)-1
    bottom = math.ceil(h/2 - .675*focal/6.52)+1
    return left, top, w-left, bottom


class Bloom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.handler, _ = route.link(route.example())

    def observe(self, assets, runner):
        entries, paths, body = assets
        before = actions.program(actions.badges.program(actions.mouse.program(body)), self.handler)
        program = gate.passage.program(before)
        if runner is bloom:
            program = bloom.program(program)
        with patch.object(actions.view, "VIEWS", fixture._SIZES):
            return asyncio.run(runner.run(entries, paths, program, route.source.route._IDS,
                                          route.source.route._POINTS))

    def check_garden(self, before, after, size):
        area = _region(size)
        left, top, right, bottom = area
        delta = ImageChops.difference(before, after).getbbox()
        self.assertIsNotNone(delta)
        self.assertTrue(left <= delta[0] < delta[2] <= right and
                        top <= delta[1] < delta[3] <= bottom, delta)
        old, new = before.crop(area), after.crop(area)
        total = old.width * old.height
        black, remaining, revealed = 0, 0, 0
        petals, leaves = [0]*4, [0]*4
        for y in range(old.height):
            for x in range(old.width):
                p, q = old.getpixel((x, y)), new.getpixel((x, y))
                black += max(p) <= 20
                remaining += max(q) <= 20
                revealed += max(p) <= 20 and min(q) >= 200
                # Check solid petals and leaves in every flower cluster.
                quarter = 4*x//old.width
                if all(r > 135 and r > g+70 and r > b+50 for r, g, b in (p, q)):
                    petals[quarter] += 1
                if all(g > 115 and g > r+55 and g > b+30 for r, g, b in (p, q)):
                    leaves[quarter] += 1
        self.assertGreater(black, total//8)
        self.assertLess(remaining, black//5)
        self.assertGreater(revealed, black//2)
        self.assertGreater(min(petals), total//160)
        self.assertGreater(min(leaves), total//100)

    def test_original_and_fixed_share_the_same_swatches(self):
        assets = garden.inputs()
        original = self.observe(assets, gate.passage)
        fixed = self.observe(assets, bloom)
        for size, (old, first), (new, second) in zip(fixture._SIZES, original, fixed, strict=True):
            with self.subTest(size=size):
                for sample, frames, counts in ((old, first, gate._COUNTS), (new, second, _EXPECTED)):
                    self.assertIsInstance(sample, dict, sample)
                    self.assertEqual(sample["input"], counts)
                    self.assertTrue(all(type(v) is int for v in sample["input"].values()))
                    self.assertEqual(sample["draw"]["textureUnique"], 2)
                    self.assertEqual(sample["draw"]["textureLoaded"], 3)
                    self.assertEqual(len(frames), 7)
                    for frame in frames:
                        actions.view.frame(frame, size)
                for a, b in zip(first[:6], second[:6], strict=True):
                    self.assertIsNone(ImageChops.difference(_rgb(a), _rgb(b)).getbbox())
                self.check_garden(_rgb(first[-1]), _rgb(second[-1]), size)

    def test_shared_hedge_material_rejected(self):
        results = self.observe(garden.inputs(shared=True), bloom)
        for size, (code, frames) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(code, str)
                self.assertRegex(code, r"^ROOM_[A-Z_]+$")
                self.assertIsNone(frames)


if __name__ == "__main__":
    unittest.main()
