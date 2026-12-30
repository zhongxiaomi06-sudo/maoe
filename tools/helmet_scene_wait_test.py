"""Camera waits must satisfy both the wall clock and the frame floor on both passes."""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_wash_test as timed  # noqa: E402

# Zero-based assertions in each lap. The restart itself has no camera wait.
WAITS = {3: (3500, 90), 5: (3500, 90), 7: (1000, 12), 13: (3500, 90)}


def frame_plan(plan):
    result = copy.deepcopy(plan)
    for step in result["steps"]:
        if "sceneMs" in step:
            step["sceneFrames"] = {3500: 90, 1000: 12}[step["sceneMs"]]
    return result


class SceneWait(unittest.TestCase):
    prepare = timed.Wash.prepare
    prepare_home = timed.Wash.prepare_home
    handoff = timed.Wash.handoff
    run_fixture = timed.Wash.run_fixture

    def fixture(self, wash):
        timed.Wash.fixture(self, wash)
        self.old = self.req["plans"]
        self.req["plans"] = [frame_plan(p) for p in self.old]
        self.stride = 22 if wash else 17

    def test_return_both_rounds_and_viewports(self):
        self.observe(False)

    def test_wash_both_rounds_and_viewports(self):
        self.observe(True)

    def observe(self, wash):
        self.fixture(wash)
        # Includes a separate read-only audit and comparison of both views.
        report = self.run_fixture("observed")
        self.assertEqual(h.inputs(self.store, "demo"), self.originals)
        self.assertEqual([v["viewport"] for v in report["views"]], [
            dict(width=1366, height=768), dict(width=1920, height=1080),
        ])
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"] and view["subdirectory"])
            self.assertEqual((view["frames"], view["actions"], view["assertions"]),
                             (44, 17, 24) if wash else (34, 13, 18))
            rows, stats = view["touchFrames"], view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"], stats["unattributed"]),
                             (2, 14 if wash else 10, 0))
            for lap, offset in enumerate((0, self.stride), 1):
                group = rows[offset:offset+self.stride]
                self.assertTrue(all(row["round"] == lap for row in group))
                self.assertEqual((group[0]["stage"], group[0]["hits"]), (0, 0))
                last = group[-1]
                self.assertIs(last["transitioned"], True)
                self.assertEqual((last["stage"], last["endPicks"], last["endDrops"]),
                                 (7, 6, 2) if wash else (5, 5, 1))
                if wash:
                    self.assertEqual(group[0]["washMs"], 0)
                    self.assertTrue(2500 <= last["washMs"] <= 6500)
            for i, (step, spec) in enumerate(zip(view["steps"], plan["steps"], strict=True)):
                wait = WAITS.get(i % self.stride)
                if not wait:
                    self.assertNotIn("observedMs", step)
                    self.assertNotIn("observedFrames", step)
                    continue
                self.assertEqual((spec["sceneMs"], spec["sceneFrames"]), wait)
                self.assertIs(step["textMatched"], True)
                for field, low, high in (("observedMs", wait[0], 20000),
                                         ("observedFrames", wait[1], 4096)):
                    self.assertIs(type(step[field]), int)
                    self.assertTrue(low <= step[field] <= high)
            self.check_receipts(view, plan)

        # Re-hashing a forged report cannot replace a missing second-round reading.
        folder = self.store / "helmet" / "runs" / report["seal"]
        path = folder / "report.json"
        forged = json.loads(path.read_bytes())
        del forged["views"][1]["steps"][self.stride+13]["observedFrames"]
        path.write_bytes(h.canonical(forged))
        (folder / "receipt.sha256").write_bytes(h.sha(path.read_bytes()).encode())
        with self.assertRaises(ValueError):
            h.audit(self.store, "fixture", report["seal"])

    def check_receipts(self, view, plan):
        def check(candidate):
            h.check_view(candidate, plan, touch=True, transition=self.req["touch"]["transition"])

        # Exercise inclusive bounds independently of the actual refresh rate.
        bounds = copy.deepcopy(view)
        for offset in (0, self.stride):
            for index, (ms, frames) in WAITS.items():
                bounds["steps"][offset+index].update(
                    observedMs=20000 if offset else ms, observedFrames=4096 if offset else frames,
                )
        check(bounds)
        for index, field, values in (
            (3, "observedFrames", (None, True, 90.0, 89, 4097)),
            (5, "observedMs", (None, True, 3500.0, 3499, 20001)),
            (self.stride+7, "observedFrames", (11, 12.0)),
            (self.stride+7, "observedMs", (999, 1000.0)),
            (self.stride+13, "observedFrames", (None, 89)),
            (14, "observedFrames", (90,)),
            (self.stride-1, "observedFrames", (12,)),
        ):
            for value in values:
                forged = copy.deepcopy(view)
                step = forged["steps"][index]
                if value is None:
                    del step[field]
                else:
                    step[field] = value
                with self.subTest(i=index, field=field, value=value), self.assertRaises(ValueError):
                    check(forged)

    def test_no_mixed_viewports_or_reuse_of_time_only_approval(self):
        for wash in (False, True):
            self.fixture(wash)
            plans = self.req["plans"]
            h.validate(self.req)
            h.validate(dict(self.req, plans=self.old))
            for side in (0, 1):
                mixed = plans.copy()
                mixed[side] = self.old[side]
                with self.subTest(wash=wash, side=side), self.assertRaises(ValueError):
                    h.validate(dict(self.req, plans=mixed))
            with patch.object(h.browser, "observe_desktop") as browser:
                original = self.handoff(plans=self.old)
                revised = self.handoff()
                self.assertEqual(original["sha256"], revised["sha256"])
                self.assertNotEqual(original["seal"], revised["seal"])
                with self.assertRaisesRegex(ValueError, "APPROVAL"):
                    self.handoff(confirm=original["seal"])
                browser.assert_not_called()

    def test_only_paired_frame_floors_on_designated_scene_readings(self):
        for wash in (False, True):
            self.fixture(wash)
            plan = self.req["plans"][0]
            for scope in ({}, {"survey": True}, {"numeric_surface": True}, {"dial": True}):
                with self.subTest(scope=scope), self.assertRaises(ValueError):
                    h.browser.validate_plan(plan, **scope)
            for index, field, value in (
                (3, "sceneFrames", None), (5, "sceneMs", None), (7, "sceneFrames", 90),
                (3, "sceneFrames", 12), (3, "sceneFrames", 89), (5, "sceneFrames", 91),
                (7, "sceneFrames", 12.0), (13, "sceneFrames", True), (13, "sceneMs", 3000),
                (0, "sceneFrames", 90), (1, "sceneFrames", 90), (2, "sceneFrames", 90),
                (14, "sceneFrames", 90), (self.stride-2, "sceneFrames", 12),
                (3, "observedFrames", 90),
            ):
                bad = copy.deepcopy(plan)
                for offset in (0, self.stride):
                    step = bad["steps"][offset+index]
                    if value is None:
                        del step[field]
                    else:
                        step[field] = value
                with self.subTest(wash=wash, i=index, field=field, value=value):
                    with self.assertRaises(ValueError):
                        h.browser.validate_plan(bad, touch=self.req["touch"])
            bad = copy.deepcopy(plan)
            # 90.0 compares equal to 90 in Python. Check the second lap's type too.
            bad["steps"][self.stride+3]["sceneFrames"] = 90.0
            with self.assertRaises(ValueError):
                h.browser.validate_plan(bad, touch=self.req["touch"])


if __name__ == "__main__":
    unittest.main()
