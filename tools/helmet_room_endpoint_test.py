"""Synthetic receipts for the narrow two-view terminal pick correction."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_ending_test as prior  # noqa: E402
import helmet_room_endpoint as app  # noqa: E402

h = app.h
NEW = "3"*40
PICK = ("ROOM_MEET_PICK", None)
COUNTS = dict(prior.COUNTS, bound=1, unbound=1, meshHit=1)


class Evidence(unittest.TestCase):
    def setUp(self):
        prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.endpoint = self.base / "room-endpoint"
        self.wrap = self.enterContext(patch.object(app.visitor, "program", return_value=b"visitor"))
        self.fixed = [(dict(draw=sample["draw"], input=COUNTS), pics) for sample, pics in self.results8]
        self.walk = self.enterContext(patch.object(app.visitor, "run", AsyncMock(return_value=self.fixed)))

    def prepare(self, views=None):
        self.meet.return_value = views if views is not None else [PICK, PICK]
        seal = prior.Evidence.send(self)["seal"]
        self.previous_result = prior.Evidence.send(self, confirm=seal)
        self.failed = self.ending / seal
        self.payload120 = dict(self.plan, endingRelease=prior.NEW, endingSeal=seal)
        for mock in (self.history, self.bind, self.assemble, self.enhance, self.finish):
            mock.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.payload120, **extra), self.guard, self.bind)

    def test_audits_failure_without_repeating_and_uses_garden(self):
        self.prepare()
        self.assertEqual(self.previous_result["status"], "blocked")
        self.assertTrue(self.previous_result["verified"])
        self.assertEqual(self.previous_result["views"], [
            dict(width=w, height=hgt, code="ROOM_MEET_PICK") for w, hgt in prior.fixture.view.VIEWS])
        self.assertEqual({f.name for f in self.failed.iterdir()}, prior.fixture.prior.BASE)
        saved = {f: f.read_bytes() for f in [*self.failed.iterdir(), *self.ending.glob("*.claim")]}
        self.assertEqual(app.FIELDS, app.ending.FIELDS | {"endingRelease", "endingSeal"})
        preview = self.send()
        self.assertEqual(self.history.call_count, 7)
        self.assertEqual(self.history.call_args_list[0], call(prior.NEW, NEW))
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.enhance.assert_called_once_with(b"passage")
        self.finish.assert_called_once_with(b"garden")
        self.wrap.assert_called_once_with(b"garden")
        self.assertFalse(self.endpoint.exists())
        self.walk.assert_not_awaited()
        old = json.loads(saved[self.failed / "manifest.json"])
        files = dict(old["files"], observer=h.sha(b"visitor"))
        raw = h.canonical(dict(old, release=NEW, scope="room-endpoint", files=files,
                               endingRelease=prior.NEW, endingSeal=self.failed.name))
        seal = h.sha(raw)
        self.assertEqual(preview["seal"], seal)
        self.assertEqual(preview["files"], files)
        self.assertFalse(preview["executed"])
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "observed")
        self.assertTrue(out["verified"] and out["current"] and out["privateOnly"])
        self.assertFalse(out["readOnly"] or out["accepted"] or out["submitted"])
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        self.assertEqual([self.assemble.call_count, self.finish.call_count, self.wrap.call_count], [3]*3)
        self.walk.assert_awaited_once_with(*self.assets[:2], b"visitor", self.ids, self.points)
        for run in (self.display, self.mouse, self.run, self.exercise, self.visit, self.paint, self.meet):
            run.assert_awaited_once()
        folder = self.endpoint / seal
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.endpoint / claim).read_text(), seal)
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        for row in out["views"]:
            self.assertEqual(row["sample"]["input"], COUNTS)
            self.assertEqual(len(row["frames"]), 8)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.assertEqual(prior.Evidence.send(self, audit=self.failed.name),
                         dict(self.previous_result, readOnly=True))
        self.assertEqual(saved, {f: f.read_bytes() for f in saved})
        self.meet.assert_awaited_once()
        self.walk.assert_awaited_once()

    def reject_history(self, views):
        self.prepare(views)
        self.assertTrue(self.previous_result["verified"])
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.wrap.assert_not_called()
        self.meet.assert_awaited_once()
        self.walk.assert_not_awaited()
        self.assertFalse(self.endpoint.exists())

    def test_rejects_success(self):
        self.reject_history(self.results8)

    def test_rejects_one_success(self):
        self.reject_history([PICK, self.results8[1]])

    def test_rejects_unrelated_failures(self):
        self.reject_history([("ROOM_MEET_DRAW", None)]*2)

    def test_rejects_one_wrong_failure(self):
        self.reject_history([("ROOM_MEET_TARGET", None), PICK])

    def test_exact_inputs_and_different_observer(self):
        self.prepare()
        for key in ("endingRelease", "endingSeal"):
            job = self.payload120.copy()
            del job[key]
            with self.assertRaisesRegex(ValueError, "ROOM_INPUT"):
                app.handoff(self.home, "demo", NEW, job, self.guard, self.bind)
        for bad in (dict(target=True), dict(endingRelease=NEW), dict(endingRelease="1"*40),
                    dict(endingSeal="2"*64), dict(endingSeal="A"*64), dict(gardenSeal="3"*64),
                    dict(points=self.points[::-1]), dict(audit="0"*64, confirm="0"*64)):
            with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                self.send(**bad)
        with self.assertRaises(ValueError):
            app.handoff(self.home, "other", NEW, self.payload120, self.guard, self.bind)
        self.finish.return_value = b"changed"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send()
        self.wrap.assert_not_called()
        self.finish.return_value = b"ending"
        for duplicate in (b"garden", b"ending"):
            self.wrap.return_value = duplicate
            with self.assertRaisesRegex(ValueError, "ROOM_PROGRAM"):
                self.send()
        self.wrap.return_value = b"visitor"
        seal = self.send()["seal"]
        self.wrap.return_value = b"changed"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(confirm=seal)
        self.assertFalse(self.endpoint.exists())
        self.walk.assert_not_awaited()

    def test_recheck_chain_and_exact_failure_before_confirm_and_audit(self):
        self.prepare()
        seal = self.send()["seal"]
        paths = [self.previous / "32.png", self.folder / "48-3.png", self.last / "32-4.png",
                 self.six / "48-5.png", self.seven / "32-6.png", self.earlier / "48-6.png",
                 *self.failed.iterdir(), *self.ending.glob("*.claim")]
        for stage in ("confirm", "audit"):
            for path in paths:
                data = path.read_bytes()
                path.write_bytes(data + b"x")
                with self.subTest(stage=stage, path=path.name), self.assertRaises(ValueError):
                    self.send(**{stage: seal})
                path.write_bytes(data)
            if stage == "confirm":
                self.assertFalse(self.endpoint.exists())
                self.send(confirm=seal)
        old = (self.failed / "report.json").read_bytes()
        for change in (dict(code="ROOM_MEET_DRAW"), dict(extra=1), dict(width=48)):
            altered = json.loads(old)
            altered["views"][0].update(change)
            prior.rewrite(self.failed, altered)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.send(audit=seal)
        self.walk.assert_awaited_once()

    def test_rejects_both_duplicates_at_capture(self):
        self.prepare()
        (a, first), (b, second) = self.fixed
        self.fixed[0] = a, (*first[:6], first[0], first[7])
        self.fixed[1] = b, (*second[:7], second[6])
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual([v["code"] for v in out["views"]], ["ROOM_ENDING_REPEAT"]*2)
        self.assertEqual({p.name for p in (self.endpoint / seal).iterdir()}, prior.fixture.prior.BASE)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_rehashed_counts_and_last_frames(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.endpoint / seal
        report = (folder / "report.json").read_bytes()
        for index, earlier in ((6, 0), (7, 6)):
            path = folder / f"32-{index}.png"
            original = path.read_bytes()
            copied = (folder / f"32-{earlier}.png").read_bytes()
            path.write_bytes(copied)
            obj = json.loads(report)
            obj["views"][0]["frames"][index] = h.sha(copied)
            prior.rewrite(folder, obj)
            with self.assertRaisesRegex(ValueError, "ROOM_ENDING_REPEAT"):
                self.send(audit=seal)
            path.write_bytes(original)
        for altered in (dict(bound=0), dict(unbound=True), dict(meshHit=0),
                        dict(arrivals=7), dict(ended=0)):
            obj = json.loads(report)
            obj["views"][0]["sample"]["input"].update(altered)
            prior.rewrite(folder, obj)
            with self.subTest(change=altered), self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
                self.send(audit=seal)
        self.walk.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
