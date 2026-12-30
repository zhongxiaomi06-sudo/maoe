"""Synthetic route, gesture, package and rejection cases. Never start a browser."""

import copy
import hashlib
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book_plan as book  # noqa: E402
import helmet_orbit_plan as orbit  # noqa: E402

VIEWS = ((1366, 768), (1920, 1080))
CIRCLES = ((683, 376, 100), (960, 530, 140))


def drags(ms=360):
    return [[dict(action="drag", x=w//2+dx, y=h//2-88, toX=w//2, toY=h//2+82, ms=ms)
             for dx in (-90, 0, 90)] for w, h in VIEWS]


def names(bg=0):
    return {"index.html", "maoe-book.js", "maoe-progress.js", "a9.webp", "b0.webp", "c0.webp",
            *(f"a{i}.webp" if i == bg else f"a{i}.png" for i in range(9)),
            *(f"b{i}.png" for i in range(2, 8)),
            *(f"c{i}.png" for i in (1, 2, 3, 4, 5, 7, 8))}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class OrbitPlan(unittest.TestCase):
    def test_exact_visits_and_budget(self):
        rows = drags()
        original = copy.deepcopy(rows)
        old = book.plans(rows)
        pair = orbit.plans(rows)
        orbit.validate(pair)
        self.assertEqual(rows, original)
        self.assertEqual(old, book.plans(rows))
        for p, dimensions, inputs in zip(pair, VIEWS, rows, strict=True):
            self.assertEqual((p["width"], p["height"]), dimensions)
            self.assertIs(p["subdirectory"], True)
            steps = p["steps"]
            self.assertEqual(len(steps), 60)
            self.assertEqual(Counter(s["action"] for s in steps),
                             {"assert": 15, "wait": 13, "click": 5, "key": 4, "drag": 3,
                              "down": 2, "up": 2, "move": 16})
            self.assertEqual(steps[1:4], inputs)
            self.assertEqual([s["key"] for s in steps if s["action"] == "key"],
                             ["Tab", "Space", "Enter", "Space"])
            self.assertEqual([s["selector"] for s in steps if s["action"] == "click"],
                             ["#turnPage", "#turnPage", "#restart", "#prevPage", "#turnPage"])
            waits = [s for s in steps if s["action"] == "wait"]
            self.assertEqual([s["selector"] for s in waits],
                             ["#ready", "#finished", "#ready", "#frame2", "#frame3", "#frame4",
                              "#finished", "#ready", "#orbitPaused", "#finished", "#ready",
                              "#ready", "#ready"])
            self.assertEqual([s["ms"] for s in waits], [3000]*8 + [2900] + [3000]*4)
            for selector, texts in [
                ("#bookCount", [f"已完成 {n} / 4" for n in (1, 2, 2, 3, 3, 3)]),
                ("#chapterMark", ["第三章", "第二章", "第三章"]),
                ("#count", ["0%", "100%", "0%", "0%"]),
            ]:
                self.assertEqual([s["textSha256"] for s in steps if s.get("selector") == selector],
                                 list(map(digest, texts)))
            self.assertEqual([i for i, s in enumerate(steps, 1) if s.get("visible") is False],
                             [31, 51])
            self.assertEqual(len({id(s) for s in steps}), 60)

    def test_press_pause_release_and_resume(self):
        for p, (x, y, r) in zip(orbit.plans(drags()), CIRCLES, strict=True):
            steps = p["steps"]
            for stroke, quarters in ((steps[22:29], 4), (steps[31:44], 10)):
                self.assertEqual(stroke[0], dict(action="down", x=x+r, y=y))
                self.assertEqual(stroke[1], dict(action="move", x=x+r-2, y=y))
                self.assertEqual(stroke[-1], dict(action="up"))
                cycle = [(x, y+r), (x-r, y), (x, y-r), (x+r, y)]
                self.assertEqual(stroke[2:-1], [dict(action="move", x=a, y=b)
                                                for a, b in (cycle*3)[:quarters]])
            self.assertEqual(steps[29], dict(action="wait", selector="#orbitPaused", ms=2900))
            self.assertEqual(steps[30], dict(action="assert", selector="#finished", visible=False))
            self.assertEqual(steps[44], dict(action="wait", selector="#finished", ms=3000))
            self.assertEqual(steps[45]["textSha256"], digest("100%"))
            self.assertEqual(steps[59]["textSha256"], digest("0%"))

    def test_source_drags_and_time_limit(self):
        pair = drags(2000)
        for row in pair:
            row[0]["ms"] = 1900
        orbit.validate(orbit.plans(pair))
        pair[1][0]["ms"] += 1
        with self.assertRaisesRegex(ValueError, "LIMIT"):
            orbit.plans(pair)
        for change in ({"ms": True}, {"y": False}, {"x": 1}, {"toY": 500.0}, {"ms": 59},
                       {"action": "move"}, {"more": 1}, {"toX": 0}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pair = drags()
                pair[0][0].update(change)
                orbit.plans(pair)
        for wrong in (None, drags()[:1], tuple(drags()), [drags()[0], [None]*3],
                      [drags()[0], drags()[1][:1]*3]):
            with self.assertRaises(ValueError):
                orbit.plans(wrong)

    def test_exact_archive(self):
        for p in orbit.plans(drags()):
            for bg in range(6):
                archive = names(bg)
                orbit.validate_view(p, dict.fromkeys(archive))
                orbit.validate_view(p, archive)
            for missing in names():
                with self.subTest(missing=missing), self.assertRaises(ValueError):
                    orbit.validate_view(p, (names() - {missing}) | {"extra.png"})
            for wrong in (None, names(6), names(9), names() | {"another.js"},
                          (names() - {"c7.png"}) | {"c6.png"}, list(names()) + ["a9.webp"]):
                with self.assertRaises(ValueError):
                    orbit.validate_view(p, wrong)
            old = {k for k in names() if not k.startswith("c")}
            with self.assertRaises(ValueError):
                orbit.validate_view(p, old)
            with self.assertRaises(ValueError):
                book.validate_view(p, old)

    def test_exact_pair_and_rejections_before_observation(self):
        good = orbit.plans(drags())
        for bad in (None, good[:1], good[::-1], [good[0], good[0]], tuple(good),
                    book.plans(drags()), [dict(good[0], subdirectory=1), good[1]],
                    [dict(good[0], extra=True), good[1]]):
            with self.assertRaises(ValueError):
                orbit.validate(bad)
        for i in range(60):
            pair = copy.deepcopy(good)
            page = pair[i % 2]
            page["steps"][i]["extra"] = False
            with self.subTest(i=i), self.assertRaises(ValueError):
                orbit.validate(pair)
            with self.subTest(i=i), self.assertRaises(ValueError):
                orbit.validate_view(page, names())

    def test_single_view_rebuilds_inputs_and_gesture(self):
        good = orbit.plans(drags())
        for i, change in ((1, {"x": 1}), (2, {"y": False}), (9, {"key": "Enter"}),
                          (22, {"action": "move"}), (23, {"x": 781.0}), (24, {"x": 684}),
                          (29, {"ms": 3000}), (30, {"visible": 0}), (43, {"action": "down"}),
                          (45, {"textSha256": digest("99%")}), (52, {"selector": "#turnPage"}),
                          (55, {"textSha256": digest("已完成 2 / 4")})):
            pair = copy.deepcopy(good)
            page = pair[0]
            page["steps"][i].update(change)
            with self.subTest(i=i), self.assertRaises(ValueError):
                orbit.validate(pair)
            with self.subTest(i=i), self.assertRaises(ValueError):
                orbit.validate_view(page, names())


if __name__ == "__main__":
    unittest.main()
