"""Synthetic replay data for the cross-tab observer and its separate private ledger."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_dial_blur as app  # noqa: E402
import helmet_dial_resume_test as old  # noqa: E402

driver = app.driver


def observation(size, loss=5):
    state = old.observation(size)
    endpoint = tuple(driver.points(size))[-1]
    for i, row in enumerate(state["samples"]):
        window = i not in (3, 4)
        events = driver._GAME[i]
        if i >= loss:
            n = len(driver._GAME[loss])
            events = events[:n] + "l" + events[n:]
        row.update(events=events, window=window, otherWindow=not window,
                   pointer=int(i >= 2), peer=driver._PEER[i], viewport=list(size),
                   point=[1, *endpoint] if i >= 4 else None)
        state["pictures"][i] = old.image(*size)
    return state


class Records(unittest.TestCase):
    def test_capture_notification_can_be_delayed_but_never_skipped(self):
        for size in driver.SIZES:
            for loss in (3, 4, 5, 6, 7):
                with self.subTest(size=size, loss=loss):
                    driver.check_state(size, observation(size, loss))

    def test_wrong_window_and_misordered_events_rejected(self):
        size = driver.SIZES[0]
        for i, field, value in (
            (2, "capture", False), (2, "pointer", True), (3, "window", True),
            (3, "otherWindow", False), (3, "capture", True), (4, "pointer", 2),
            (3, "peer", "FPM"), (4, "peer", "F"), (4, "peer", "FMP"),
            (4, "peer", "FPMM"), (4, "events", "KDgmmmmBU"), (5, "peer", "FPM"),
            (5, "events", "KDgmmmmBF"), (5, "focus", False), (5, "actual", 67.1),
            (5, "window", False), (6, "keyHit", 0), (6, "events", "KDgmmmmBFlK"),
            (6, "target", 68), (7, "target", 69), (8, "hit", 1), (8, "target", 68),
            (9, "round", 1), (9, "events", "KDgmmmmBlFKKDgmmmmUlRR"),
        ):
            with self.subTest(i=i, field=field):
                state = observation(size, 3)
                state["samples"][i][field] = value
                with self.assertRaises(ValueError):
                    driver.check_state(size, state)

    def test_release_bound_to_exact_parent_coordinate_despite_route_tolerance(self):
        size = driver.SIZES[0]
        state = observation(size)
        plans = driver.plans()
        plans[0]["steps"][5]["x"] += 1
        driver.base.validate(plans)
        with self.assertRaisesRegex(ValueError, "BLUR_RELEASE"):
            driver.check_state(size, state, plan=plans[0])
        for row in state["samples"][4:]:
            row["point"][1] += 1
        driver.check_state(size, state, plan=plans[0])

    def test_partial_result_keeps_only_proven_samples(self):
        size = driver.SIZES[1]
        state = observation(size)
        for field in ("samples", "pictures"):
            state[field] = state[field][:4]
        state["stage"] = "AWAY_UP"
        with self.assertRaises(ValueError):
            driver.check_state(size, state)
        state["code"] = "BLUR_RELEASE"
        driver.check_state(size, state)
        state["samples"][3]["target"] += .1
        with self.assertRaisesRegex(ValueError, "BLUR_DRIFT"):
            driver.check_state(size, state)


class Ledger(unittest.TestCase):
    compile = old.Ledger.compile
    install = old.Ledger.install

    def setUp(self):
        old.Ledger.setUp(self)
        self.blur = self.base / "dial-blurs"
        self.views = [observation(size) for size in driver.SIZES]
        self.browser = self.enterContext(patch.object(driver, "run",
                                                     AsyncMock(return_value=self.views)))

    def send(self, req=None, release=old.RELEASE):
        return app.handoff(self.store, old.KEY, release, self.spec if req is None else req,
                           self.guard, self.pipe)

    def confirm(self):
        return self.send(dict(self.spec, confirm=self.send()["seal"]))

    def test_both_scopes_use_same_package_independent_claims_and_audits(self):
        old_entry = old.Ledger.send
        resize = old_entry(self)
        blur = self.send()
        self.assertEqual((blur["scope"], resize["scope"]), ("dial-blur", "dial-resume"))
        self.assertEqual(blur["sha256"], resize["sha256"])
        self.assertNotEqual(blur["seal"], resize["seal"])
        self.assertFalse(self.root.exists() or self.blur.exists())
        with self.assertRaisesRegex(ValueError, "RESUME_CHANGED"):
            self.send(dict(self.spec, confirm=resize["seal"]))
        self.browser.assert_not_awaited()
        prior = old_entry(self, dict(self.spec, confirm=resize["seal"]))
        self.assertEqual(prior["status"], "observed")
        result = self.confirm()
        self.assertEqual(result["seal"], blur["seal"])
        self.assertEqual(result["status"], "observed")
        self.assertEqual([r["frames"] for r in result["views"]], [10, 10])
        self.assertFalse(result["accepted"] or result["rightsVerified"] or result["submitted"])
        self.assertEqual(self.browser.call_args.args, self.run.call_args.args)
        self.assertEqual(len(list(self.blur.glob("*.claim"))), 1)
        self.assertEqual(len(list(self.root.glob("*.claim"))), 1)
        before = {p: p.stat().st_mtime_ns for p in self.base.rglob("*")}
        self.assertEqual(self.send(dict(audit=blur["seal"])),
                         dict(result, readOnly=True, executed=False))
        self.assertEqual(self.send(dict(audit=blur["seal"]), "f"*40)["status"], "historical")
        self.assertEqual(old_entry(self, dict(audit=resize["seal"])),
                         dict(prior, readOnly=True, executed=False))
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.base.rglob("*")})
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.confirm()
        self.browser.assert_awaited_once()
        self.run.assert_awaited_once()

    def test_failed_release_keeps_prefix_and_audit_rechecks_order(self):
        state = self.views[0]
        state.update(stage="AWAY_UP", code="BLUR_RELEASE", samples=state["samples"][:4],
                     pictures=state["pictures"][:4])
        result = self.confirm()
        self.assertEqual(result["status"], "blocked")
        self.assertEqual([r["frames"] for r in result["views"]], [4, 10])
        self.assertEqual(result["views"][0]["code"], "BLUR_RELEASE")
        seal = result["seal"]
        self.assertEqual(self.send(dict(audit=seal)), dict(result, readOnly=True, executed=False))
        folder = self.blur / seal
        data = json.loads((folder / "report.json").read_bytes())
        data["views"][1]["samples"][4]["peer"] = "FMP"
        raw = old.h.canonical(data)
        (folder / "report.json").write_bytes(raw)
        (folder / "receipt.sha256").write_text(old.h.sha(raw))
        with self.assertRaisesRegex(ValueError, "BLUR_PEER"):
            self.send(dict(audit=seal))
        self.browser.assert_awaited_once()

    def test_wrong_parent_or_custom_script_rejected_before_start(self):
        for req in (dict(self.spec, script="test"), dict(self.spec, focus=True),
                    dict(self.spec, other="about:blank"), dict(self.spec, sha256="a"*64)):
            with self.assertRaises(ValueError):
                self.send(req)
        self.req["plans"][1]["steps"][6]["thermalTarget"] = 69
        self.install()
        with self.assertRaisesRegex(ValueError, "RESUME_ROUTE"):
            self.send()
        self.browser.assert_not_awaited()
        self.assertFalse(self.blur.exists())

    def test_observer_exception_never_leaks_private_data(self):
        self.browser.side_effect = RuntimeError("private")
        result = self.confirm()
        self.assertEqual([row["code"] for row in result["views"]], ["BLUR_BROWSER"]*2)
        self.assertNotIn("private", str(result["views"]))


if __name__ == "__main__":
    unittest.main()
