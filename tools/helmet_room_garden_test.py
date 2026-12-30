"""Synthetic gate and garden receipts. No real project or browser access."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_emblems_test as emblems  # noqa: E402
import helmet_room_gate_test as prior  # noqa: E402
import helmet_room_garden as app  # noqa: E402

h = app.h
NEW = "5"*40
COUNTS = dict(prior.COUNTS, hedge=1, hedgeDrawn=1)


class Evidence(unittest.TestCase):
    def setUp(self):
        prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.garden = self.base / "room-garden"
        self.enhance = self.enterContext(patch.object(app.bloom, "program", return_value=b"garden"))
        self.changed = [(dict(draw=sample["draw"], input=COUNTS), (*pics[:-1], emblems.picture(size, 88)))
                        for size, (sample, pics) in zip(emblems.view.VIEWS, self.shots, strict=True)]
        self.paint = self.enterContext(patch.object(app.bloom, "run", AsyncMock(return_value=self.changed)))

    def prepare(self):
        seal = prior.Evidence.send(self)["seal"]
        self.before = prior.Evidence.send(self, confirm=seal)
        self.seven = self.gate / seal
        self.job = dict(self.request, gateRelease=prior.NEW, gateSeal=seal)
        for mock in (self.history, self.bind, self.assemble, self.inject, self.attach):
            mock.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.job, **extra), self.guard, self.bind)

    def test_seal_replay_and_single_claim(self):
        self.prepare()
        self.assertEqual(app.FIELDS, app.gate.FIELDS | {"gateRelease", "gateSeal"})
        preview = self.send()
        self.assertEqual(self.history.call_count, 5)
        self.assertEqual(self.history.call_args_list[0], call(prior.NEW, NEW))
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.inject.assert_called_once_with(b"badges", b"driver")
        self.attach.assert_called_once_with(b"active")
        self.enhance.assert_called_once_with(b"passage")
        self.assertFalse(self.garden.exists())
        self.paint.assert_not_awaited()
        previous = json.loads((self.seven / "manifest.json").read_bytes())
        files = dict(previous["files"], observer=h.sha(b"garden"))
        raw = h.canonical(dict(previous, release=NEW, scope="room-garden", files=files,
                               gateRelease=prior.NEW, gateSeal=self.seven.name))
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
        self.assertEqual([self.assemble.call_count, self.attach.call_count, self.enhance.call_count], [3]*3)
        self.paint.assert_awaited_once_with(*self.assets[:2], b"garden", self.ids, self.points)
        for run in (self.display, self.mouse, self.run, self.exercise, self.visit):
            run.assert_awaited_once()
        folder = self.garden / seal
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.garden / claim).read_text(), seal)
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        for row, old in zip(out["views"], self.before["views"], strict=True):
            self.assertEqual(row["sample"]["input"], COUNTS)
            self.assertEqual(row["frames"][:-1], old["frames"][:-1])
            self.assertNotIn(row["frames"][-1], old["frames"])
            self.assertEqual(len(row["frames"]), 7)
        self.assertEqual(prior.Evidence.send(self, audit=self.seven.name), dict(self.before, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.paint.assert_awaited_once()

    def test_requires_successful_gate(self):
        self.shots[0] = "ROOM_GATE_DRAW", None
        self.prepare()
        self.assertTrue(self.before["verified"])
        self.assertEqual(self.before["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.enhance.assert_not_called()
        self.paint.assert_not_awaited()
        self.assertFalse(self.garden.exists())

    def test_pinned_history_observers_and_plan(self):
        self.prepare()
        for key in ("gateRelease", "gateSeal"):
            job = self.job.copy()
            del job[key]
            with self.assertRaisesRegex(ValueError, "ROOM_INPUT"):
                app.handoff(self.home, "demo", NEW, job, self.guard, self.bind)
        for bad in (dict(hedge=1), dict(gateRelease=NEW), dict(gateRelease="1"*40),
                    dict(gateSeal="2"*64), dict(gateSeal="A"*64), dict(usageSeal="3"*64),
                    dict(points=self.points[::-1]), dict(audit="0"*64, confirm="0"*64)):
            with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                self.send(**bad)
        self.attach.return_value = b"different"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send()
        self.enhance.assert_not_called()
        self.attach.return_value = b"passage"
        self.enhance.return_value = b"passage"
        with self.assertRaisesRegex(ValueError, "ROOM_PROGRAM"):
            self.send()
        self.enhance.return_value = b"garden"
        seal = self.send()["seal"]
        self.enhance.return_value = b"changed"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(confirm=seal)
        self.assertFalse(self.garden.exists())
        self.paint.assert_not_awaited()

    def test_five_histories_replayed_before_confirmation_and_audit(self):
        self.prepare()
        seal = self.send()["seal"]
        paths = [self.previous / "32.png", self.folder / "48-3.png", self.last / "32-4.png",
                 self.six / "48-5.png", self.seven / "32-6.png", self.seven / "receipt.sha256",
                 *self.gate.glob("*.claim")]
        for stage in ("confirm", "audit"):
            for path in paths:
                data = path.read_bytes()
                path.write_bytes(data + b"x")
                with self.subTest(stage=stage, path=path.name), self.assertRaises(ValueError):
                    self.send(**{stage: seal})
                path.write_bytes(data)
            if stage == "confirm":
                self.assertFalse(self.garden.exists())
                self.send(confirm=seal)
        self.paint.assert_awaited_once()

    def test_reject_previous_garden_and_current_interior(self):
        self.prepare()
        (a, first), (b, second) = self.changed
        self.changed[0] = a, (*first[:-1], self.shots[0][1][-1])
        self.changed[1] = b, (*second[:-1], second[-2])
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual([v["code"] for v in out["views"]], ["ROOM_GARDEN_PRIOR", "ROOM_GARDEN_AFTER"])
        self.assertEqual({p.name for p in (self.garden / seal).iterdir()}, emblems.prior.BASE)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_only_one_view_with_valid_counts(self):
        self.prepare()
        sample, pics = self.changed[0]
        self.changed[0] = dict(sample, input=dict(COUNTS, hedgeDrawn=True)), pics
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual(out["views"][0]["code"], "ROOM_COUNTS")
        self.assertEqual({p.name for p in (self.garden / seal).iterdir()},
                         emblems.prior.BASE | {f"48-{i}.png" for i in range(7)})
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_audit_rejects_rehashed_frame_or_counts(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.garden / seal
        path = folder / "48-6.png"
        original = path.read_bytes()
        report = (folder / "report.json").read_bytes()

        def replace(obj):
            raw = h.canonical(obj)
            (folder / "report.json").write_bytes(raw)
            (folder / "receipt.sha256").write_text(h.sha(raw))

        for source, code in ((self.seven / "48-6.png", "ROOM_GARDEN_PRIOR"),
                             (folder / "48-0.png", "ROOM_GARDEN_AFTER")):
            copied = source.read_bytes()
            path.write_bytes(copied)
            obj = json.loads(report)
            obj["views"][1]["frames"][-1] = h.sha(copied)
            replace(obj)
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                self.send(audit=seal)
        path.write_bytes(original)
        for key in ("secondModel", "hedge", "hedgeDrawn"):
            obj = json.loads(report)
            obj["views"][1]["sample"]["input"][key] = 0
            replace(obj)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
                self.send(audit=seal)
        self.paint.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
