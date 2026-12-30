"""Exercise the same unmarked GLB before and after the scoped pick binding."""

import asyncio
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_actions_test as route  # noqa: E402
import helmet_room_ending as ending  # noqa: E402
import helmet_room_visitor as visitor  # noqa: E402
import helmet_room_visitor_fixture as source  # noqa: E402

actions, fixture = route.actions, route.fixture
garden = ending.garden
_EXPECTED = dict(ending._COUNTS, bound=1, unbound=1, meshHit=1)


class Visitor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.handler, _ = route.link(route.example())

    def observe(self, assets, runner):
        entries, paths, body = assets
        original = actions.program(actions.badges.program(actions.mouse.program(body)), self.handler)
        prior = garden.bloom.program(garden.gate.passage.program(original))
        with patch.object(actions.view, "VIEWS", fixture._SIZES):
            return asyncio.run(runner.run(entries, paths, runner.program(prior),
                                          route.source.route._IDS, route.source.route._POINTS))

    def rejected(self, results, expected):
        for size, (code, pictures) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertEqual(code, expected)
                self.assertIsNone(pictures)

    def test_same_model_and_click(self):
        assets = source.inputs()
        self.rejected(self.observe(assets, ending.meet), "ROOM_MEET_PICK")
        for size, (sample, pictures) in zip(fixture._SIZES, self.observe(assets, visitor), strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(sample, dict, sample)
                self.assertEqual(sample["input"], _EXPECTED)
                self.assertTrue(all(type(n) is int for n in sample["input"].values()))
                self.assertEqual(len(pictures), 8)
                hashes = [actions.view.frame(pic, size) for pic in pictures]
                self.assertNotIn(hashes[-1], hashes[:-1])
                # Both before and after arrival the click is on the solid,
                # warm-colored second GLB, away from the moving first GLB.
                w, h = size
                focus = 3*w//4, h//2
                with Image.open(BytesIO(pictures[6])) as start, Image.open(BytesIO(pictures[7])) as end:
                    rgb = start.convert("RGB").getpixel(focus)
                    self.assertGreater(rgb[0], rgb[2]+20)
                    self.assertEqual(end.convert("RGB").getpixel(focus), rgb)

    def test_existing_key_is_not_overwritten(self):
        # Defer the expected rejection until _view checks finish(). A failed
        # teardown (including the fixture's original-key check) must fail here.
        exercise = visitor._exercise

        async def check_conflict(*args):
            try:
                return await exercise(*args)
            except ValueError as exc:
                if str(exc) != "ROOM_MEET_CONFLICT":
                    raise
                return str(exc), None

        with patch.object(visitor, "_exercise", check_conflict):
            results = self.observe(source.inputs(conflict=True), visitor)
        for size, (sample, pictures) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(sample, dict, sample)
                self.assertEqual(sample["input"], "ROOM_MEET_CONFLICT")
                self.assertIsNone(pictures)


if __name__ == "__main__":
    unittest.main()
