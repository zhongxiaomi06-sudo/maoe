"""Replayed, bounded camera settling on a genuine two-round synthetic return."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_gesture_test as item  # noqa: E402


def slow(plan):
    # All extra frames are observations of the native reading, never extra input.
    first = plan["steps"]
    actions = [s for s in first if s["action"] in ("click", "drag")]
    assert len(actions) == 13
    one = [dict(action="wait", selector="#reading")]
    for index, count in enumerate((1, 5, 11, 4, 1, 1, 5)):
        if index:
            one.append(actions[index - 1])
        one.extend(dict(item.doors.reading(index), visible=True) for _ in range(count))
    assert len(one) == 35
    return dict(width=plan["width"], height=plan["height"],
                steps=[*one, actions[6], *copy.deepcopy(one)])


class Return(unittest.TestCase):
    prepare = item.Gesture.prepare
    handoff = item.Gesture.handoff
    run_fixture = item.Gesture.run_fixture

    def setUp(self):
        item.Gesture.prepare_home(self)
        self.req["plans"] = [slow(p) for p in self.req["plans"]]

    def test_only_identical_route_with_verifiable_readings(self):
        h.validate(self.req)
        plan = self.req["plans"][0]
        for args in ({}, {"numeric_surface": True}, {"survey": True}):
            with self.assertRaises(ValueError):
                h.browser.validate_plan(plan, **args)
        for key in ("home", "pack", "next", "collect"):
            req = copy.deepcopy(self.req)
            del req["touch"]["transition"][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                h.validate(req)
        for label, i, change in [
            ("hidden", 16, {"visible": False}),
            ("wrong", 30, {"textSha256": h.sha(b"5")}),
            ("foreign", 21, {"selector": "#surface"}),
            ("wait", 23, {"action": "wait", "selector": "#reading"}),
            ("input", 25, {"action": "click", "x": 22, "y": 80}),
            ("missing", 30, {"action": "click", "x": 60, "y": 100}),
        ]:
            req = copy.deepcopy(self.req)
            for p in req["plans"]:
                for offset in (0, 36):
                    p["steps"][i+offset].update(change)
            with self.subTest(label=label), self.assertRaises(ValueError):
                h.validate(req)
        for steps in (plan["steps"][:-1], plan["steps"]+[plan["steps"][-1]],
                      plan["steps"]+[plan["steps"][-1]]*2):
            with self.assertRaises(ValueError):
                h.browser.validate_plan(dict(plan, steps=steps), touch=self.req["touch"])

    def test_both_rounds_collect_and_return_before_restarting(self):
        report = self.run_fixture("observed")
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (72, 13, 56))
            self.assertEqual([view["touchFrames"][i]["stage"] for i in (29, 30, 36, 65, 66)],
                             [4, 5, 0, 4, 5])
            self.assertEqual(view["touch"]["transitions"], 10)
            self.assertEqual(view["touch"]["endDrops"], 2)
            forged = copy.deepcopy(plan)
            forged["steps"][67]["textSha256"] = h.sha(b"4")
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(view, forged, touch=True, transition=self.req["touch"]["transition"])


if __name__ == "__main__":
    unittest.main()
