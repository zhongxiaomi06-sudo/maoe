"""Synthetic four-chapter gesture and archive checks. No browser or game execution."""

import hashlib
import sys
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_finale_plan as finale  # noqa: E402
import helmet_orbit_plan as orbit  # noqa: E402
from helmet_orbit_plan_test import CIRCLES, VIEWS, drags, names as previous_names  # noqa: E402

# Independent viewport CSS pixels, in order of sprinkles, pour, bowl.
POINTS = (((538, 490), (824, 433), (683, 546)), ((755, 689), (1160, 610), (960, 769)))


def names(background=0):
    return previous_names(background) | {
        "d0.webp", "d2.png", "d3.png", "d4.png", "d5.png", "d6.png",
    }


def text(selector, value):
    return dict(action="assert", selector=selector, textSha256=hashlib.sha256(value.encode()).hexdigest())


class FinalePlan(unittest.TestCase):
    def test_entry_uses_three_real_gestures_and_reaches_empty_finale(self):
        source = drags(440)
        saved = deepcopy(source)
        pair = finale.plans(source, "entry")
        finale.validate(pair)
        self.assertEqual(source, saved)
        for p, view, first, (x, y, r) in zip(pair, VIEWS, saved, CIRCLES, strict=True):
            finale.validate_view(p, names())
            self.assertEqual((p["width"], p["height"]), view)
            self.assertIs(p["subdirectory"], True)
            steps = p["steps"]
            self.assertEqual(steps[1:4], first)
            self.assertEqual([s.get("selector") or s.get("key") for s in steps[4:16]], [
                "#finished", "#turnPage", "#ready", "Tab", "Space", "#frame2",
                "Enter", "#frame3", "Space", "#finished", "#turnPage", "#ready",
            ])
            cycle = [(x, y+r), (x-r, y), (x, y-r), (x+r, y)]
            self.assertEqual(steps[16:33], [
                dict(action="down", x=x+r, y=y), dict(action="move", x=x+r-2, y=y),
                *(dict(action="move", x=a, y=b) for a, b in (cycle*4)[:14]), dict(action="up"),
            ])
            self.assertEqual(steps[33:], [
                dict(action="wait", selector="#finished", ms=3000),
                dict(action="click", selector="#turnPage"),
                dict(action="wait", selector="#ready", ms=3000),
                text("#chapterMark", "第四章"), text("#bookCount", "已完成 3 / 4"),
                text("#count", "0 / 2"),
            ])

    def test_early_warning_then_pour_two_drops_award_restart(self):
        pair = finale.plans(drags())
        self.assertEqual(pair, finale.plans(drags(), "full"))
        finale.validate(pair)
        entry = finale.plans(drags(), "entry")
        for p, start, (left, right, bowl) in zip(pair, entry, POINTS, strict=True):
            def drop(source, ms):
                return dict(action="drag", x=source[0], y=source[1], toX=bowl[0], toY=bowl[1], ms=ms)

            steps = p["steps"]
            self.assertEqual(steps[:39], start["steps"])
            self.assertEqual(steps[39:], [
                drop(left, 420), dict(action="wait", selector="#earlyTip", ms=1500),
                text("#count", "0 / 2"),
                drop(right, 1500), dict(action="wait", selector="#poured", ms=3000),
                text("#count", "1 / 2"),
                drop(left, 420), dict(action="wait", selector="#sprinkled", ms=1500),
                dict(action="assert", selector="#finished", visible=False),
                drop(left, 420), dict(action="wait", selector="#finished", ms=3000),
                text("#count", "2 / 2"), text("#bookCount", "已完成 4 / 4"),
                text("#bookAward", "全篇完成"), dict(action="click", selector="#restart"),
                dict(action="wait", selector="#ready", ms=3000),
                text("#count", "0 / 2"), text("#bookCount", "已完成 4 / 4"),
            ])

    def test_cancel_releases_before_zero_check_and_normal_play(self):
        pair = finale.plans(drags(), "cancel")
        finale.validate(pair)
        for p, full in zip(pair, finale.plans(drags()), strict=True):
            finale.validate_view(p, names())
            steps, normal = p["steps"], full["steps"]
            early = normal[39]
            self.assertEqual(steps[:39], normal[:39])
            self.assertEqual(steps[39:44], [
                dict(action="down", x=early["x"], y=early["y"]),
                dict(action="move", x=early["toX"], y=early["toY"]),
                dict(action="key", key="Escape"), dict(action="up"),
                dict(action="assert", selector="#earlyTip", visible=False),
            ])
            self.assertEqual(steps[44:], normal[41:])

    def test_worst_case_budget_and_distinct_steps(self):
        inputs = drags(2000)
        for items in inputs:
            items[0]["ms"] = 1900
        for kind, length, waits, claims, budget in [
            ("entry", 39, 9, 3, 30100), ("full", 57, 14, 11, 44860),
            ("cancel", 60, 13, 12, 42990),
        ]:
            pair = finale.plans(inputs, kind)
            finale.validate(pair)
            for page in pair:
                steps = page["steps"]
                self.assertEqual(len(steps), length)
                self.assertEqual(len({id(s) for s in steps}), length)
                counts = Counter(s["action"] for s in steps)
                self.assertEqual((counts["wait"], counts["assert"]), (waits, claims))
                self.assertEqual(sum(s.get("ms", 50 if s["action"] == "key" else 0)
                                     for s in steps), budget)
                self.assertLessEqual(budget, 45000)
        inputs[0][0]["ms"] += 1
        with self.assertRaisesRegex(ValueError, "LIMIT"):
            finale.plans(inputs)

    def test_archive_exact_set_and_no_legacy_fallback(self):
        for page in finale.plans(drags()):
            for i in range(6):
                finale.validate_view(page, dict.fromkeys(names(i)))
                finale.validate_view(page, names(i))
            for missing in names():
                with self.subTest(missing=missing), self.assertRaises(ValueError):
                    finale.validate_view(page, (names() - {missing}) | {"extra.png"})
            for bad in [None, names(7), previous_names(), names() | {"d1.png"},
                        list(names() - {"d5.png"}) + ["d2.png"], [None]*34]:
                with self.assertRaises(ValueError):
                    finale.validate_view(page, bad)
            with self.assertRaises(ValueError):
                orbit.validate_view(page, previous_names())

    def test_reject_wrong_view_or_mixed_routes_and_bad_inputs(self):
        pair = finale.plans(drags())
        for bad in [None, pair[:1], pair[::-1], tuple(pair), [pair[0], pair[0]], orbit.plans(drags()),
                    [pair[0], finale.plans(drags(), "cancel")[1]],
                    [finale.plans(drags(), "entry")[0], pair[1]],
                    [dict(pair[0], subdirectory=1), pair[1]], [dict(pair[0], extra=1), pair[1]]]:
            with self.assertRaises(ValueError):
                finale.validate(bad)
        for kind in [None, True, [], "preload", "FULL", "restart"]:
            with self.assertRaises(ValueError):
                finale.plans(drags(), kind)
        for bad in [None, [], drags()[:1], tuple(drags()), [[None]*3, drags()[1]],
                    [drags()[0][:1]*3, drags()[1]]]:
            with self.assertRaises(ValueError):
                finale.plans(bad)

    def test_rebuild_rejects_changed_coordinates_waits_text_and_types(self):
        for kind, index, change in [
            ("entry", 1, dict(x=5)), ("entry", 3, dict(ms=True)), ("entry", 8, dict(key="Tab")),
            ("entry", 16, dict(x=783.0)), ("entry", 18, dict(y=475)),
            ("entry", 34, dict(selector="#prevPage")), ("entry", 36, text("#chapterMark", "第三章")),
            ("full", 39, dict(x=539)), ("full", 40, dict(ms=1499)),
            ("full", 42, dict(ms=1250)), ("full", 42, dict(toY=545)),
            ("full", 43, dict(selector="#ready")), ("full", 47, dict(visible=0)),
            ("full", 48, dict(y=491)), ("full", 52, text("#bookAward", "已完成")),
            ("full", 56, text("#bookCount", "已完成 3 / 4")),
            ("cancel", 41, dict(key="Enter")), ("cancel", 43, dict(visible=True)),
        ]:
            pair = finale.plans(drags(), kind)
            page = pair[0]
            page["steps"][index].update(change)
            with self.subTest(kind=kind, index=index, change=change):
                with self.assertRaises(ValueError):
                    finale.validate(pair)
                with self.assertRaises(ValueError):
                    finale.validate_view(page, names())

    def test_reject_added_commands_and_dropped_proofs(self):
        for kind in ("entry", "full", "cancel"):
            source = finale.plans(drags(), kind)
            for index in range(len(source[0]["steps"])):
                pair = deepcopy(source)
                page = pair[index % 2]
                page["steps"][index]["extra"] = False
                with self.subTest(kind=kind, index=index), self.assertRaises(ValueError):
                    finale.validate(pair)
                with self.subTest(kind=kind, index=index), self.assertRaises(ValueError):
                    finale.validate_view(page, names())
            pair = deepcopy(source)
            pair[0]["steps"].pop()
            with self.assertRaises(ValueError):
                finale.validate(pair)


if __name__ == "__main__":
    unittest.main()
