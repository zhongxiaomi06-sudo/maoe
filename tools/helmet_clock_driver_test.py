"""Exercise both browser clocks against an archived, synthetic illustrated game."""

import asyncio
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_clock_driver as driver  # noqa: E402
import helmet_illustrated_finish_test as finish  # noqa: E402


def routes(tick):
    # The disposable core wins one tick after a long jump.
    return [dict(level=i, frames=tick+1, releases=[-tick]) for i in range(1, 9)]


class Rhythm(unittest.TestCase):
    def test_release_after_previous_sample_and_first_hold_threshold(self):
        self.assertEqual(driver.timings(routes(29)[0]), [[14, 234]])
        self.assertEqual(driver.timings(routes(181)[1]), [[1201, 1501]])
        course = dict(frames=181, releases=[-29, 79, -181])
        self.assertEqual(driver.timings(course), [[14, 234], [591, 651], [1201, 1501]])
        for values, code in (([], "RANGE"), ([-27], "SPACING"), ([7], "SPACING"),
                             ([-29, 38], "SPACING"), ([-29, -60], "SPACING"),
                             ([-29, 183], "RANGE")):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "^CLOCK_"+code+"$"):
                driver.timings(dict(course, releases=values))

    def test_route_order_and_scope(self):
        all_levels = routes(29)
        self.assertEqual(driver.sequence(all_levels, "controlled"), all_levels)
        self.assertEqual(driver.sequence(all_levels, "realtime"), all_levels[1:2])
        with self.assertRaisesRegex(ValueError, "^CLOCK_MODE$"):
            driver.sequence(all_levels, "replay")
        for altered in (all_levels[:-1], all_levels[::-1], [all_levels[1]] + all_levels[1:]):
            with self.assertRaisesRegex(ValueError, "^CLOCK_ROUTES$"):
                driver.sequence(altered, "realtime")

    def test_clock_offsets_and_real_hold_categories_are_distinct(self):
        points = [[14, 234], [591, 651]]
        exact = [[14, 234, 220], [591, 651, 60]]
        driver._keys(points, exact, True)
        delayed = [[17, 240, 223], [595, 660, 65]]
        driver._keys(points, delayed, False)
        with self.assertRaisesRegex(ValueError, "^CLOCK_OFFSET$"):
            driver._keys(points, delayed, True)
        with self.assertRaisesRegex(ValueError, "^CLOCK_KEYS$"):
            driver._keys(points, exact[:1], False)
        for row, code in (([0, True, 220], "TIME"), ([0, 180000, 220], "TIME"),
                          ([0, 220], "TIME"), ([14, 233, 219], "HOLD"),
                          ([14, 3014, 3000], "HOLD"), ([14, 14, 220], "HOLD")):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "^CLOCK_"+code+"$"):
                driver._keys(points, [row, exact[1]], False)
        with self.assertRaisesRegex(ValueError, "^CLOCK_HOLD$"):
            driver._keys(points, [exact[0], [591, 811, 220]], False)


class ClockBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = finish.Finish()
        cls.addClassCleanup(case.doCleanups)
        case.setUp()
        files, digest, size = finish.base.page.assemble(case.store, case.req)
        blob = driver.h.archive.package(files)
        cls.files = driver.h.archive.verify_package(blob)
        cls.expected = (digest, size)

    def observe(self, tick, mode):
        self.assertEqual(len(self.files), 25)
        scenes = asyncio.run(driver.run(self.files, routes(tick), mode))
        blob = driver.h.archive.package(self.files)
        self.assertEqual((driver.h.sha(blob), len(blob)), self.expected)
        self.assertEqual(len(scenes), len(driver.SIZES))
        for size, scene in zip(driver.SIZES, scenes, strict=True):
            with self.subTest(size=size):
                details = {k: v for k, v in scene.items() if k != "pictures"}
                self.assertNotIn("code", details, details)
                self.assertEqual(scene["stage"], "CLOSE")
                frames = scene["pictures"]
                self.assertEqual(len(frames), 17 if mode == "controlled" else 1)
                for frame in frames:
                    self.assertTrue(frame.startswith(b"\x89PNG\r\n\x1a\n"))
                    self.assertEqual(struct.unpack(">II", frame[16:24]), size)
                if mode == "controlled":
                    self.assertEqual(scene["verified"], 8)
                    self.assertEqual(scene["logs"], [[[14, 234, 220]]] * 8)
                    self.assertEqual((scene["level"], scene["index"]), (1, 0))
                    for i in range(0, 16, 2):
                        self.assertTrue(frames[i] != frames[i+1] != frames[i+2])
                else:
                    self.assertEqual((scene["level"], scene["index"], scene["verified"]), (2, 1, 1))
                    self.assertEqual(len(scene["logs"]), 1)
                    driver._keys([[1201, 1501]], scene["logs"][0], False)
                    self.assertEqual(scene["latest"], scene["logs"][0][0])

    def test_controlled_eight_levels_and_reset(self):
        self.observe(29, "controlled")

    def test_realtime_second_level(self):
        self.observe(181, "realtime")


if __name__ == "__main__":
    unittest.main()
