"""The sixth physical click must open the gate and reveal the second GLB."""

import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_actions_test as route  # noqa: E402
import helmet_room_gate_fixture as gate  # noqa: E402
import helmet_room_passage as passage  # noqa: E402
import helmet_room_usage as usage  # noqa: E402

actions, fixture = route.actions, route.fixture
_EXPECTED = dict(usage._COUNTS, trusted=6, picks=6, approaches=6, moves=6, restores=6,
                 opened=1, entered=1, secondModel=1)


class Passage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.handler, _ = route.link(route.example())

    def observe(self, *, show_second=True):
        with patch.object(actions.view, "VIEWS", fixture._SIZES):
            entries, paths, base = fixture.inputs(gate.module(show_second=show_second))
            original = actions.badges.program(actions.mouse.program(base))
            driver = passage.program(actions.program(original, self.handler))
            return asyncio.run(passage.run(entries, paths, driver, route.source.route._IDS,
                                           route.source.route._POINTS))

    def test_gate_to_visible_second_model(self):
        for size, (sample, pictures) in zip(fixture._SIZES, self.observe(), strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(sample, dict, sample)
                self.assertEqual(sample["draw"]["loadedMask"], 3)
                self.assertEqual(sample["draw"]["drawnMask"], 1)
                self.assertEqual(sample["input"], _EXPECTED)
                self.assertTrue(all(type(v) is int for v in sample["input"].values()))
                self.assertEqual(len(pictures), 7)
                hashes = [actions.view.frame(picture, size) for picture in pictures]
                self.assertGreaterEqual(len(set(hashes[:6])), 4)
                self.assertNotIn(hashes[-1], hashes[:6])

    def test_room_change_without_second_model(self):
        results = self.observe(show_second=False)
        for size, (code, pictures) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertEqual(code, "ROOM_GATE_SECOND")
                self.assertIsNone(pictures)


if __name__ == "__main__":
    unittest.main()
