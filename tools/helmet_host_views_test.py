"""Equivalent desktop observations on the two extra data-host viewports."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_dial_keys_test as dial  # noqa: E402
import helmet_stories_test as survey  # noqa: E402

PAIR = ((1280, 720), (1440, 900))


def resize(plans):
    result = copy.deepcopy(plans)
    for plan, (width, height) in zip(result, PAIR, strict=True):
        plan.update(width=width, height=height)
        for step in plan["steps"]:
            if step["action"] == "wheel":
                step.update(x=round(width * .7), y=height // 2)
    return result


class DesktopPair(unittest.TestCase):
    def fixture(self, kind):
        case = dial.DialKeys() if kind == "dial" else survey.Stories()
        self.addCleanup(case.doCleanups)
        case.setUp()
        return case.fixture

    def compare(self, kind):
        fixture = self.fixture(kind)
        old = fixture.handoff()
        plans = resize(fixture.req["plans"])
        preview = fixture.handoff(plans=plans)
        self.assertEqual(preview["sha256"], old["sha256"])
        self.assertNotEqual(preview["seal"], old["seal"])
        with patch.object(h.browser, "observe_desktop") as browser:
            with self.assertRaisesRegex(ValueError, "APPROVAL"):
                fixture.handoff(plans=plans, confirm=old["seal"])
            browser.assert_not_called()
        actual = fixture.handoff(plans=plans, confirm=preview["seal"])
        self.assertTrue(actual["verified"] and actual["current"])
        self.assertEqual(actual["status"], "observed",
                         [(v.get("code"), v.get("failedStep")) for v in actual["views"]])
        self.assertFalse(actual["accepted"] or actual["submitted"] or actual["modelCalls"])
        for view, (width, height) in zip(actual["views"], PAIR, strict=True):
            self.assertEqual(view["viewport"], dict(width=width, height=height))
            self.assertTrue(view["subdirectory"])
            if kind == "dial":
                self.assertEqual((view["frames"], view["actions"]), (44, 11))
            else:
                self.assertEqual((view["frames"], view["actions"]), (61, 53))
                self.assertEqual([r["storyScroll"] for r in view["steps"] if "storyScroll" in r],
                                 ["secondPrimary", "secondaryEnd", "start"])

    def test_tied_result_wheel_trace(self):
        self.compare("survey")

    def test_dial_keyboard_trace(self):
        self.compare("dial")

    def test_pair_only_and_original_scope(self):
        for host in ("dial", "survey"):
            f = self.fixture(host)
            old = f.req["plans"]
            a, b = resize(old)
            h.validate(dict(f.req, plans=[a, b]))
            for pair in ([a], [a, a], [a, old[1]], [old[0], b],
                         [a, dict(b, subdirectory=False)], [a, dict(b, gridLayout=True)],
                         [a, dict(b, height=901)], [a, dict(b, maskedOutput="#value")]):
                with self.subTest(pair=len(pair), host=host), self.assertRaises(ValueError):
                    h.validate(dict(f.req, plans=pair))
            for extra in (dict(source="private"), dict(orders=["f"*64]), dict(relative=True)):
                with self.subTest(host=host, extra=extra), self.assertRaises(ValueError):
                    h.validate(dict(f.req, plans=[a, b], **extra))
            for wrong in ({}, {"numeric_surface": True}, {"touch": {}},
                          {"survey": True, "dial": True}):
                with self.subTest(host=host, wrong=wrong), self.assertRaises(ValueError):
                    h.browser.validate_plan(a, **wrong)

    def test_mouse_routes_must_match_and_have_real_input_and_text(self):
        f = self.fixture("dial")
        plans = resize(dial.t.pair(dial.t.full_day()))
        h.validate(dict(f.req, plans=plans))
        click = dial.t.click("start")
        read = dial.t.text("step", "1 / 8")
        tab = dial.key("Tab", "start")
        for first, second in (([click], [click]), ([read], [read]), ([tab, read], [tab, read]),
                              ([read, tab], [read, tab]), ([read, click], [read, click]),
                              ([click, read], [click, read, read])):
            with self.assertRaises(ValueError):
                h.validate(dict(f.req, plans=[dict(plans[0], steps=first),
                                              dict(plans[1], steps=second)]))

    def test_dimensions_are_distinct_and_reversing_the_pair_does_not_replay(self):
        for host in ("dial", "survey"):
            old = self.fixture(host).req["plans"]
            new = resize(old)

            def key(rows, survey_only=host == "survey"):
                return h.observation_key("demo", "a"*40, "b"*64, rows, survey=survey_only)

            self.assertNotEqual(key(old), key(new))
            self.assertEqual(key(new), key(new[::-1]))
            changed = copy.deepcopy(new)
            for p in changed:
                claim = next(s for s in p["steps"] if "textSha256" in s)
                claim["textSha256"] = "f"*64
            self.assertEqual(key(new) == key(changed), host == "survey")


if __name__ == "__main__":
    unittest.main()
