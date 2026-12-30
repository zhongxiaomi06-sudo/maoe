"""Synthetic inputs for the fixed, two-chapter desktop observation."""

import copy
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book_plan as book  # noqa: E402
import helmet_browser as browser  # noqa: E402
import helmet_heating as heating  # noqa: E402


def drags(ms=360):
    return [[dict(action="drag", x=w//2+dx, y=h//2-90, toX=w//2, toY=h//2+80, ms=ms)
             for dx in (-100, 0, 100)] for w, h in ((1366, 768), (1920, 1080))]


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class BookPlan(unittest.TestCase):
    def test_two_visits_and_chapter_only_restart(self):
        inputs = drags()
        original = copy.deepcopy(inputs)
        keys = heating.plans("keys")
        plans = book.plans(inputs)
        book.validate(plans)
        self.assertEqual(original, inputs)
        self.assertEqual(heating.plans("keys"), keys)
        for spec, old, items in zip(plans, keys, inputs, strict=True):
            self.assertEqual(spec.keys(), old.keys())
            self.assertEqual((spec["width"], spec["height"]), (old["width"], old["height"]))
            self.assertIs(spec["subdirectory"], True)
            steps = spec["steps"]
            self.assertEqual(len(steps), 58)
            self.assertEqual([s["ms"] for s in steps if s["action"] == "wait"], [3000]*11)
            self.assertEqual([s for s in steps if s["action"] == "drag"], items*2)
            self.assertEqual([s["selector"] for s in steps if s["action"] == "click"],
                             ["#turnPage", "#restart", "#turnPage", "#turnPage"])
            self.assertEqual([s["key"] for s in steps if s["action"] == "key"],
                             ["Tab", "Space", "Enter", "Space"])
            self.assertEqual([s["selector"] for s in steps if s["action"] == "wait"],
                             ["#ready", "#finished", "#ready", "#frame2", "#frame3",
                              "#frame4", "#finished", "#ready", "#ready", "#finished",
                              "#ready"])
            for selector, texts in [
                ("#chapterMark", ["第一章", "第二章", "第二章", "第一章", "第二章"]),
                ("#bookCount", [f"已完成 {n} / 4" for n in (0, 1, 1, 2, 2, 2, 2, 2)]),
                ("#count", ["0 / 3", "1 / 3", "2 / 3", "3 / 3", "1 / 4", "2 / 4",
                            "3 / 4", "4 / 4", "4 / 4", "1 / 4", "0 / 3", "1 / 3",
                            "2 / 3", "3 / 3", "1 / 4"]),
            ]:
                self.assertEqual([s["textSha256"] for s in steps if s.get("selector") == selector],
                                 list(map(digest, texts)))
            self.assertEqual([i for i, s in enumerate(steps) if s.get("textTransition")],
                             [i+1 for i, s in enumerate(steps) if s["action"] == "drag"])
            self.assertEqual([s["selector"] for s in steps if s.get("visible") is False],
                             ["#turnPage"]+["#finished"]*4)

    def test_drag_validation_and_whole_route_budget(self):
        for patch in ({"action": "click"}, {"ms": True}, {"ms": 59}, {"x": 7},
                      {"x": False}, {"toY": 300.0}, {"focus": "#press"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                rows = drags()
                rows[1][0].update(patch)
                book.plans(rows)
        for wrong in (None, drags()[:1], [drags()[0], drags()[1][:2]], [drags()[0], [None]*3],
                      [drags()[0], drags()[1][:1]*3]):
            with self.assertRaises(ValueError):
                book.plans(wrong)
        rows = drags(2000)
        for row in rows:
            row[0]["ms"] = 1900
        book.validate(book.plans(rows))
        rows[1][0]["ms"] += 1
        with self.assertRaisesRegex(ValueError, "LIMIT"):
            book.plans(rows)

    def test_no_partial_reordered_or_extended_plans(self):
        good = book.plans(drags())
        for bad in (None, good[:1], good[::-1], [good[0], good[0]], tuple(good),
                    [dict(good[0], subdirectory=1), good[1]],
                    [dict(good[0], extra=True), good[1]]):
            with self.assertRaises(ValueError):
                book.validate(bad)
        for index in range(len(good[0]["steps"])):
            with self.subTest(index=index), self.assertRaises(ValueError):
                damaged = copy.deepcopy(good)
                damaged[index % 2]["steps"][index]["extra"] = False
                book.validate(damaged)

    def test_changed_replay_inputs_or_assertions_are_rejected(self):
        for i, change in [(3, {"visible": 0}), (5, {"ms": 361}), (6, {"textTransition": 1}),
                          (13, {"selector": "#restart"}), (19, {"key": "Space"}),
                          (31, {"textSha256": digest("已完成 1 / 4")}),
                          (44, {"x": 684}), (53, {"ms": 3001})]:
            with self.subTest(index=i), self.assertRaises(ValueError):
                plan = book.plans(drags())
                plan[0]["steps"][i].update(change)
                book.validate(plan)


def files(background=0):
    names = ["index.html", "maoe-book.js", "maoe-progress.js", "b0.webp", "a9.webp"]
    names += [f"a{i}.webp" if i == background else f"a{i}.png" for i in range(9)]
    names += [f"b{i}.png" for i in range(2, 8)]
    return dict.fromkeys(names, b"x")


class DriverAdmission(unittest.TestCase):
    def test_single_view_requires_the_exact_book_archive(self):
        plans = book.plans(drags())
        with patch.object(browser, "_run", return_value=({}, [])) as launch:
            for plan in plans:
                for bg in range(6):
                    browser.observe_desktop(files(bg), plan, evidence=True, artwork=True)
                    self.assertEqual(launch.await_args.args[2], plan["steps"])
                    self.assertIs(launch.await_args.kwargs["artwork"], True)
            self.assertEqual(launch.await_count, 12)
            launch.reset_mock()
            for missing in files():
                wrong = files()
                wrong["foreign.png"] = wrong.pop(missing)
                with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "^INPUT$"):
                    browser.observe_desktop(wrong, plans[0], evidence=True, artwork=True)
            for wrong in [files(6), files(9), dict(files(), **{"reader.js": b"x"}),
                          {k: v for k, v in files().items() if k != "b7.png"}]:
                with self.assertRaisesRegex(ValueError, "^INPUT$"):
                    browser.observe_desktop(wrong, plans[1], evidence=True, artwork=True)
            for mode in [dict(evidence=True), dict(artwork=True),
                         dict(artwork=True, evidence=True, workshop=True)]:
                with self.assertRaisesRegex(ValueError, "^INPUT$"):
                    browser.observe_desktop(files(), plans[0], **mode)
            launch.assert_not_called()

    def test_no_old_route_or_package_substitution(self):
        plan = book.plans(drags())[0]
        short = heating.plans("keys")[0]
        old = dict.fromkeys(["index.html", "heating.js", *(f"b{i}.png" for i in range(9))], b"x")
        with patch.object(browser, "_run", return_value=({}, [])) as launch:
            browser.observe_desktop(old, short, evidence=True, artwork=True)
            launch.assert_awaited_once()
            launch.reset_mock()
            for archive, spec in [(old, plan), (files(), short),
                                  (files(), dict(plan, steps=plan["steps"][:-1]))]:
                with self.assertRaisesRegex(ValueError, "^INPUT$"):
                    browser.observe_desktop(archive, spec, evidence=True, artwork=True)
            for i, change in [(6, {"textTransition": 1}), (19, {"key": "Space"}),
                              (44, {"ms": 361}), (45, {"textSha256": "0"*64})]:
                altered = copy.deepcopy(plan)
                altered["steps"][i].update(change)
                with self.subTest(i=i), self.assertRaisesRegex(ValueError, "^INPUT$"):
                    browser.observe_desktop(files(), altered, evidence=True, artwork=True)
            # Both copies match each other, but the gesture is outside the stage.
            for i in (5, 44):
                plan["steps"][i]["x"] = 5
            with self.assertRaisesRegex(ValueError, "^INPUT$"):
                browser.observe_desktop(files(), plan, evidence=True, artwork=True)
            launch.assert_not_called()


_MIB = 1024**2
_SIZE = dict(width=1920, height=1080)


def shot(size=64, last=0):
    # Only the header, dimensions and bytes enter the screenshot budget.
    return (b"\x89PNG\r\n\x1a\n" + bytes(8) + (1920).to_bytes(4, "big")
            + (1080).to_bytes(4, "big") + bytes(size-25) + bytes([last]))


class FrameBudget(unittest.TestCase):
    def test_bytes_must_match_in_full_and_in_this_view(self):
        first, repeat, changed = shot(), shot(), shot(last=1)
        self.assertIsNot(first, repeat)
        view = browser._FrameBudget(_SIZE, book=True)
        self.assertIs(view.retain(first), first)
        self.assertIs(view.retain(repeat), first)
        self.assertIs(view.retain(changed), changed)
        self.assertEqual((view.total, view.distinct), (192, 128))
        other = browser._FrameBudget(_SIZE, book=True)
        self.assertIs(other.retain(repeat), repeat)
        old = browser._FrameBudget(_SIZE, book=False)
        old.retain(first)
        self.assertIs(old.retain(repeat), repeat)

    def test_repeated_frames_still_count_toward_total(self):
        data = shot(4*_MIB)
        for is_book, count in ((False, 24), (True, 48)):
            budget = browser._FrameBudget(_SIZE, book=is_book)
            for _ in range(count):
                budget.retain(data)
            self.assertEqual(budget.total, count*4*_MIB)
            with self.assertRaisesRegex(ValueError, "^SCREENSHOT$"):
                budget.retain(data)

    def test_distinct_and_per_frame_caps(self):
        budget = browser._FrameBudget(_SIZE, book=True)
        # Model a nearly full pool without allocating 96 MiB in the test.
        budget.total = budget.distinct = 96*_MIB-64
        budget.retain(shot())
        budget.retain(shot())
        self.assertEqual(budget.distinct, 96*_MIB)
        with self.assertRaisesRegex(ValueError, "^SCREENSHOT$"):
            budget.retain(shot(last=2))
        for is_book in (False, True):
            budget = browser._FrameBudget(_SIZE, book=is_book)
            budget.retain(shot(9*_MIB))
            for wrong in (shot(9*_MIB+1), bytes(64), shot()[:16]+bytes(8)):
                with self.assertRaisesRegex(ValueError, "^SCREENSHOT$"):
                    budget.retain(wrong)


if __name__ == "__main__":
    unittest.main()
