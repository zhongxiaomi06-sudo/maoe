"""Capture timeouts are sealed failure locations, never partial scene evidence."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_gesture_test as gesture  # noqa: E402

OLD = dict(ok=False, code="CANVAS_CAPTURE_TIMEOUT")


def timeout(step, action, source):
    return dict(OLD, failedStep=step, failedAction=action,
                failedPhase="CAPTURE", timeoutSource=source)


class Capture(unittest.TestCase):
    prepare = gesture.Gesture.prepare

    def setUp(self):
        gesture.Gesture.prepare_home(self)
        self.plan = self.req["plans"][0]
        self.route = self.req["touch"]["transition"]
        browser = patch.object(h.browser, "observe_desktop", side_effect=AssertionError("BROWSER"))
        browser.start()
        self.addCleanup(browser.stop)

    def check(self, view):
        h.check_view(view, self.plan, touch=True, transition=self.route)

    def test_only_initial_or_the_bound_step_and_action(self):
        self.check(OLD)
        h.check_view(OLD, self.plan, touch=True)
        for source in ("FRAME", "VIEW"):
            self.check(timeout(0, "initial", source))
            for index, step in enumerate(self.plan["steps"], 1):
                self.check(timeout(index, step["action"], source))
        for index, action in ((0, "wait"), (1, "initial"), (2, "click"), (3, "assert"),
                              (11, "click"), (len(self.plan["steps"])+1, "assert")):
            with self.subTest(step=index, action=action), self.assertRaisesRegex(
                ValueError, "CHANGED"
            ):
                self.check(timeout(index, action, "FRAME"))

    def test_no_counts_frames_or_unbound_diagnostics(self):
        view = timeout(11, "drag", "FRAME")
        for key in view:
            altered = view.copy()
            del altered[key]
            with self.subTest(missing=key), self.assertRaisesRegex(ValueError, "CHANGED"):
                self.check(altered)
        for key, bad in {
            "failedStep": [-1, 11.0, "11", True, None],
            "failedAction": ["key", "initial", None],
            "failedPhase": ["CHECK", "POST_CAPTURE", None],
            "timeoutSource": ["", "BROWSER", "frame", 1, None],
            "ok": [True, 0, None],
            "code": ["CANVAS_OBSERVE_TIMEOUT", "SCENE_TRANSITION"],
            "steps": [[]], "frames": [0], "actions": [0], "sha256": [[]],
            "touchFrames": [[]], "touch": [{}], "partial": [False], "accepted": [False],
        }.items():
            for value in bad:
                with self.subTest(key=key, value=value), self.assertRaisesRegex(
                    ValueError, "CHANGED"
                ):
                    self.check({**view, key: value})
        for step, action in ((False, "initial"), (True, "wait"), (0.0, "initial")):
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                self.check(timeout(step, action, "VIEW"))
        for scope in ({}, {"touch": True}, {"touch": True, "transition": {}},
                      {"touch": True, "transition": True}, {"surface": True},
                      {"surface": True, "touch": True, "transition": self.route}):
            with self.subTest(scope=scope), self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(view, self.plan, **scope)

    def handoff(self, observe, **extra):
        return h.handoff(
            self.store, "fixture", "d"*40, dict(self.req, **extra),
            lambda online: dict(binding="f"*64, patches=[]), lambda: None, observe=observe,
        )

    def blocked(self, views):
        pending = iter(views)
        preview = self.handoff(None)
        self.assertEqual(preview["status"], "preview")
        seal = preview["seal"]
        result = self.handoff(lambda files, plan: (next(pending), []), confirm=seal)
        audit = h.audit(self.store, "fixture", seal)
        self.assertTrue(result["current"] and audit["readOnly"])
        for row in (result, audit):
            self.assertEqual((row["status"], row["next"]), ("blocked", "CHECK_HOST"))
            self.assertTrue(row["verified"])
            self.assertFalse(row["accepted"] or row["submitted"] or row["modelCalls"])
            self.assertEqual(row["views"], views)
        folder = self.store / "helmet" / "runs" / seal
        self.assertEqual(list(folder.glob("*.png")), [])
        return folder, audit

    def test_handoff_and_audit_cannot_promote_capture_failure(self):
        folder, audit = self.blocked([timeout(0, "initial", "FRAME"), timeout(11, "drag", "VIEW")])
        report = folder / "report.json"
        receipt = folder / "receipt.sha256"
        original = h.json.loads(report.read_bytes())
        self.assertEqual(original["views"], audit["views"])
        for delta in ({"failedStep": 1}, {"timeoutSource": "OTHER"}, {"frames": 0}):
            forged = copy.deepcopy(original)
            forged["views"][1].update(delta)
            raw = h.canonical(forged)
            report.write_bytes(raw)
            receipt.write_bytes(h.sha(raw).encode())
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, "CHANGED"):
                h.audit(self.store, "fixture", audit["seal"])

    def test_legacy_timeouts_remain_blocked(self):
        self.blocked([OLD.copy(), OLD.copy()])

    def test_reject_even_one_frame_attached_to_a_timeout(self):
        seal = self.handoff(None)["seal"]
        with self.assertRaisesRegex(ValueError, "EVIDENCE"):
            self.handoff(lambda files, plan: (timeout(0, "initial", "FRAME"), [b"x"]),
                         confirm=seal)


if __name__ == "__main__":
    unittest.main()
