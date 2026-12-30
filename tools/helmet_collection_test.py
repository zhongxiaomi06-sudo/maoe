"""End-to-end synthetic collection with the real offline desktop input boundary."""

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_collection as c  # noqa: E402
from helmet_collection_fixture import fixture  # noqa: E402


class Collection(unittest.TestCase):
    def setUp(self):
        self.req = fixture()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.confirmations = 0

    def send(self, **kwargs):
        def pipe(orders, online):
            self.assertEqual([], orders)
            self.confirmations += int(online)
            return {"binding": "b"*64, "patches": []}

        return c.handoff(self.home, "fixture", "f"*40, dict(self.req, **kwargs),
                         lambda: None, pipe)

    def test_pins_before_launch(self):
        with patch.object(c.h.browser, "observe_desktop") as browser:
            self.assertEqual(self.send()["files"], 12)
            self.assertEqual(self.confirmations, 0)
            self.assertFalse(list(self.home.iterdir()))
            for name, value in [
                ("proofs", ["b"*64]*6), ("images", self.req["images"][::-1]),
                ("foreground", self.req["foreground"][::-1]),
                ("chapter", dict(self.req["chapter"], seal="remote.png")),
                ("chapter", dict(self.req["chapter"], __proto__={})),
                ("words", ["https://example.invalid"]*4), ("orders", []),
                ("plans", self.req["plans"][::-1]),
            ]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.send(**{name: value})
            bad = copy.deepcopy(self.req["plans"])
            bad[0]["steps"][2]["x"] = 40
            with self.assertRaisesRegex(ValueError, "FOLIO_HIT"):
                self.send(plans=bad)
            browser.assert_not_called()

    def with_prompts(self):
        words = self.req["words"]
        prompts = (words[2], *c.bridge.PROMPTS)
        plans = copy.deepcopy(self.req["plans"])
        for plan in plans:
            steps = []
            for action in plan["steps"]:
                steps.append(action)
                if action.get("selector") == "#count":
                    i = c.COUNTS.index(action["textSha256"])
                    steps.append(dict(action="assert", selector="#instruction",
                                      textSha256=c.h.sha(prompts[i].encode())))
            plan["steps"] = steps
        return plans

    def test_only_the_matching_prompt_can_follow_a_counter(self):
        words = self.req["words"]
        plans = self.with_prompts()
        c.validate_plans(plans, words)
        wrong = copy.deepcopy(plans)
        wrong[0]["steps"][2]["textSha256"] = c.h.sha(c.bridge.PROMPTS[0].encode())
        for invalid in (wrong, plans):
            if invalid is plans:
                invalid[0]["steps"].insert(3, invalid[0]["steps"][2])
            with self.assertRaisesRegex(ValueError, "FOLIO_PROMPT"):
                c.validate_plans(invalid, words)

    def test_caption_is_not_a_resource_key(self):
        def material(**fields):
            return c.material(dict(self.req, chapter=dict(self.req["chapter"], **fields)))

        title, call, end = "春 · 竹影摇风", "轻轻摇动窗边的风铃。", "远处的风铃慢慢停下。"
        self.assertEqual(material(title=title, call=call, end=end), material())
        for bad in [title.replace(" ", ""), title.replace(" ", "\t"), call[:-1]+"!",
                    end + "\n", end + ".png", end + "/a.png", "a9.webp", "<i>"]:
            with self.assertRaises(ValueError):
                material(msg=bad)
        with self.assertRaisesRegex(ValueError, "FOLIO_CAPTION"):
            material(title=title, second=title)
        with self.assertRaisesRegex(ValueError, "FOLIO_CAPTION"):
            material(one=call, two=end, three=call)

    def test_projected_clones_and_restart(self):
        self.req = fixture(projected=True)
        self.req["plans"] = self.with_prompts()
        self.insert_cancel()
        self.verify_round()

    def insert_cancel(self):
        for p in self.req["plans"]:
            steps = p["steps"]
            first = steps[3]
            steps[3:3] = [
                dict(action="down", x=first["x"], y=first["y"]),
                dict(action="move", x=first["toX"], y=first["toY"]),
                dict(action="key", key="Escape"), dict(action="up"),
                *copy.deepcopy(steps[1:3]),
            ]

    def test_sealed_cancel(self):
        self.req["plans"] = self.with_prompts()
        self.insert_cancel()
        c.validate_plans(self.req["plans"], self.req["words"])
        for i, change in [(3, {"x": 9}), (4, {"y": 55}), (5, {"key": "Enter"}),
                          (7, {"textSha256": c.COUNTS[1]}), (9, {"toY": 13}),
                          (10, {"textTransition": False})]:
            plans = copy.deepcopy(self.req["plans"])
            plans[0]["steps"][i].update(change)
            with self.subTest(i=i), self.assertRaises(ValueError):
                c.validate_plans(plans, self.req["words"])

    def test_timeout_audit(self):
        plan = self.req["plans"][0]
        rec = dict(ok=False, code="ART_TIMEOUT", failedStep=3, failedPhase="INPUT")
        self.assertEqual(c.frames_count(rec, plan), 0)
        for change in (dict(failedStep=0), dict(failedStep=-1), dict(failedStep=1),
                       dict(failedPhase="READY"), dict(ok=True), dict(unknown=1)):
            with self.assertRaises(ValueError):
                c.frames_count({**rec, **change}, plan)

    def test_timeout_after_early_expectation(self):
        plan = self.req["plans"][0]
        for phase in ("SETTLE", "TEARDOWN", "BROWSER_CLOSE"):
            record = dict(ok=False, code="ART_TIMEOUT", failedStep=2, failedPhase=phase)
            self.assertEqual(c.frames_count(record, plan), 0)
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                c.frames_count(dict(record, failedStep=0), plan)

    def test_early_timeout_has_auditable_receipt(self):
        seal = self.send()["seal"]
        views = [dict(ok=False, code="ART_TIMEOUT", failedStep=2, failedPhase=phase)
                 for phase in ("TEARDOWN", "BROWSER_CLOSE")]
        with patch.object(c.h.browser, "observe_desktop",
                          side_effect=[(row, []) for row in views]) as run:
            report = self.send(confirm=seal)
            self.assertEqual((report["status"], report["views"]), ("blocked", views))
            self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
            self.assertEqual(run.call_count, 2)
            self.assertEqual(self.confirmations, 1)
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.send(confirm=seal)

    def test_driver_required_before_claim(self):
        key = self.send()["seal"]
        with patch.dict(sys.modules, {"playwright.async_api": None}), \
                patch.object(c.h.browser, "observe_desktop") as run:
            for args in [{}, {"confirm": key}]:
                with self.assertRaisesRegex(ValueError, "^DEPENDENCY$"):
                    self.send(**args)
            self.assertFalse(list(self.home.iterdir()))
            self.assertEqual(self.confirmations, 0)
            run.assert_not_called()

    def test_private_collection(self):
        self.verify_round()

    def verify_round(self):
        preview = self.send()
        key = preview["seal"]
        changed = self.req["words"].copy()
        changed[0], changed[1] = changed[1], changed[0]
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(confirm=key, words=changed)
        result = self.send(confirm=key)
        self.assertEqual(self.confirmations, 1)
        self.assertEqual(result["status"], "observed",
                         [(v.get("code"), v.get("failedStep"), v.get("failedPhase"))
                          for v in result["views"]])
        for r, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(r["ok"])
            self.assertEqual(len(r["sha256"]), len(plan["steps"])+1)
        self.assertFalse(result["accepted"])
        with patch.dict(sys.modules, {"playwright.async_api": None}):
            self.assertEqual(self.send(audit=key), dict(result, readOnly=True))
        self.assertEqual(self.confirmations, 1)
        folder = self.home / "helmet" / "collections" / key
        self.assertEqual(len(list(folder.iterdir())), 5+sum(
            len(plan["steps"]) for plan in self.req["plans"]))
        for path in self.home.rglob("*"):
            if path.is_file() and path.suffix != ".png":
                data = path.read_bytes()
                self.assertNotIn(b"DISCARDED_START", data)
                self.assertNotIn(b"function ", data)
                self.assertNotIn(self.req["images"][0].encode(), data)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=key)
        self.assertEqual(self.confirmations, 1)
        frame = folder / "view-1-00.png"
        frame.write_bytes(frame.read_bytes()+b"x")
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(audit=key)


if __name__ == "__main__":
    unittest.main()
