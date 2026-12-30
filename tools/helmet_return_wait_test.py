"""Only the first reading after each real homecoming may carry a timed observation."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_return_test as fixture  # noqa: E402

READINGS = (30, 66)


class ReturnWait(unittest.TestCase):
    prepare = fixture.Return.prepare
    handoff = fixture.Return.handoff
    run_fixture = fixture.Return.run_fixture

    def setUp(self):
        fixture.Return.setUp(self)
        self.original = copy.deepcopy(self.req)
        for plan in self.req["plans"]:
            for index in READINGS:
                plan["steps"][index]["observeMs"] = 3500

    def test_only_the_two_readings_change(self):
        h.validate(self.original)
        h.validate(self.req)
        stripped = copy.deepcopy(self.req)
        for plan in stripped["plans"]:
            steps = plan["steps"]
            self.assertEqual(len(steps), 71)
            self.assertEqual(steps[:35], steps[36:])
            for index in READINGS:
                self.assertEqual(steps[index-1]["action"], "click")
                self.assertEqual(steps[index].pop("observeMs"), 3500)
                self.assertEqual(steps[index], dict(action="assert", selector="#reading",
                                                    textSha256=h.sha(b"6"), visible=True))
        self.assertEqual(stripped, self.original)

    def test_reject_wrong_position_duration_or_round(self):
        for where in ((30,), (66,), (0, 36), (28, 64), (29, 65), (31, 67),
                      (30, 31, 66, 67), (30, 35, 66)):
            req = copy.deepcopy(self.original)
            for plan in req["plans"]:
                for i in where:
                    plan["steps"][i]["observeMs"] = 3500
            with self.subTest(where=where), self.assertRaises(ValueError):
                h.validate(req)
        for value in (0, 3499, 3501, 3500.0, "3500", True, None):
            for indices in (READINGS, (66,)):
                req = copy.deepcopy(self.req)
                for plan in req["plans"]:
                    for i in indices:
                        plan["steps"][i]["observeMs"] = value
                with self.subTest(value=value, indices=indices), self.assertRaises(ValueError):
                    h.validate(req)

        # Keep two identical 35-step rounds but shift the return one step earlier.
        req = copy.deepcopy(self.req)
        for plan in req["plans"]:
            for offset in (36, 0):
                steps = plan["steps"]
                del steps[offset+19]
                steps.insert(offset+29, copy.deepcopy(steps[offset+30]))
        with self.assertRaises(ValueError):
            h.validate(req)

    def test_reject_other_routes(self):
        with self.assertRaises(ValueError):
            h.validate(dict(self.req, plans=[self.req["plans"][0], self.original["plans"][1]]))
        plan = self.req["plans"][0]
        touch = self.req["touch"]
        for mode in ({}, {"survey": True}, {"numeric_surface": True}):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                h.browser.validate_plan(plan, **mode)
            # An ordinary short plan cannot acquire this field either.
            short = dict(plan, steps=[plan["steps"][30].copy()])
            with self.subTest(short=mode), self.assertRaises(ValueError):
                h.browser.validate_plan(short, **mode)
        without_home = copy.deepcopy(touch)
        del without_home["transition"]["home"]
        with self.assertRaises(ValueError):
            h.browser.validate_plan(plan, touch=without_home)
        # Two otherwise valid rounds with one fewer trailing read each.
        steps = plan["steps"]
        shorter = dict(plan, steps=steps[:34]+steps[35:70])
        with self.assertRaises(ValueError):
            h.browser.validate_plan(shorter, touch=touch)
        with self.assertRaises(ValueError):
            h.browser.validate_plan(dict(plan, steps=steps[:35]), touch=touch)

    def test_actual_waits_and_tampered_receipts(self):
        result = self.run_fixture("observed")
        transition = self.req["touch"]["transition"]
        for view, plan, original in zip(result["views"], self.req["plans"],
                                        self.original["plans"], strict=True):
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (72, 13, 56))
            self.assertEqual(view["touch"]["transitions"], 10)
            self.assertEqual(view["touch"]["endDrops"], 2)
            self.assertEqual(tuple(i for i, row in enumerate(view["steps"]) if "observedMs" in row),
                             READINGS)
            h.check_view(view, plan, touch=True, transition=transition)
            altered = copy.deepcopy(plan)
            altered["steps"][66]["observeMs"] = 3500.0
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(view, altered, touch=True, transition=transition)
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(view, original, touch=True, transition=transition)
            for index in READINGS:
                row = view["steps"][index]
                elapsed = row["observedMs"]
                self.assertIs(type(elapsed), int)
                self.assertTrue(3500 <= elapsed <= 6500)
                self.assertIs(row["textMatched"], True)
                self.assertEqual(view["touchFrames"][index+1]["stage"], 5)
                for value in (None, 3499, 6501, float(elapsed), str(elapsed), True):
                    forged = copy.deepcopy(view)
                    target = forged["steps"][index]
                    if value is None:
                        del target["observedMs"]
                    else:
                        target["observedMs"] = value
                    with self.subTest(index=index, value=value), self.assertRaisesRegex(
                        ValueError, "CHANGED"
                    ):
                        h.check_view(forged, plan, touch=True, transition=transition)
            forged = copy.deepcopy(view)
            forged["steps"][31]["observedMs"] = 3500
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(forged, plan, touch=True, transition=transition)


if __name__ == "__main__":
    unittest.main()
