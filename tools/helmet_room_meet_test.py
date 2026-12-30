"""The seventh click uses a real ray hit and walks to a different garden pose."""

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
import helmet_room_garden as garden  # noqa: E402
import helmet_room_meet as meet  # noqa: E402
import helmet_room_meet_fixture as source  # noqa: E402

actions, fixture = route.actions, route.fixture
_EXPECTED = dict(garden._COUNTS, trusted=7, picks=7, approaches=7, moves=7, restores=7,
                 arrivals=6, ended=1)


class Meet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.handler, _ = route.link(route.example())

    def observe(self, *, wrong=False):
        entries, paths, body = source.inputs(wrong=wrong)
        original = actions.program(actions.badges.program(actions.mouse.program(body)), self.handler)
        prior = garden.bloom.program(garden.gate.passage.program(original))
        with patch.object(actions.view, "VIEWS", fixture._SIZES):
            return asyncio.run(meet.run(entries, paths, meet.program(prior),
                                        route.source.route._IDS, route.source.route._POINTS))

    def check_walk(self, pictures, size):
        w, h = size
        focus = (3*w//4, h//2)
        with Image.open(BytesIO(pictures[6])) as start, Image.open(BytesIO(pictures[7])) as end:
            first, last = start.convert("RGB"), end.convert("RGB")
            r, g, b = first.getpixel(focus)
            self.assertGreater(b, max(r, g)+50)
            self.assertEqual(last.getpixel(focus), first.getpixel(focus))
            change = ImageChops.difference(first, last)
            # Verify movement at both the old and new actor positions, so a
            # change in the marker's appearance alone cannot satisfy the test.
            focal = h/(2*math.tan(math.radians(25)))
            target = (focus[0]-w/2)*6/focal
            for x, z in ((.15, 1.75), (target+.45, .72)):
                px, py = round(w/2+focal*x/(6-z)), h//2
                box = change.crop((px-10, py-10, px+11, py+11))
                self.assertGreater(sum(n for n, rgb in box.getcolors(441) if max(rgb) > 15), 20)

    def test_seventh_click_and_arrival(self):
        for size, (sample, pictures) in zip(fixture._SIZES, self.observe(), strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(sample, dict, sample)
                self.assertEqual(sample["input"], _EXPECTED)
                self.assertTrue(all(type(v) is int for v in sample["input"].values()))
                self.assertEqual(len(pictures), 8)
                hashes = [actions.view.frame(picture, size) for picture in pictures]
                self.assertNotIn(hashes[-1], hashes[:-1])
                self.check_walk(pictures, size)

    def test_real_hit_with_substituted_return_key(self):
        results = self.observe(wrong=True)
        for size, (code, pictures) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertEqual(code, "ROOM_MEET_PICK")
                self.assertIsNone(pictures)


if __name__ == "__main__":
    unittest.main()
