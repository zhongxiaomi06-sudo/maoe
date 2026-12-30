"""Synthetic receipt chain for the seven-frame door observation."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_gate as app  # noqa: E402
import helmet_room_usage_test as prior  # noqa: E402

h = app.h
NEW = "6"*40
COUNTS = dict(trusted=6, picks=6, approaches=6, moves=6, restores=6, rejected=2,
              resizes=2, removed=1, arrivals=5, opened=1, entered=1, secondModel=1)


class Evidence(unittest.TestCase):
    def setUp(self):
        prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.gate = self.base / "room-gate"
        self.attach = self.enterContext(patch.object(app.passage, "program", return_value=b"passage"))
        self.shots = [(dict(draw=sample["draw"], input=COUNTS), (*pics, frames[-1]))
                      for (sample, pics), (_, frames) in zip(self.route, self.frames, strict=True)]
        self.visit = self.enterContext(patch.object(app.passage, "run", AsyncMock(return_value=self.shots)))

    def prepare(self):
        seal = prior.Evidence.send(self)["seal"]
        self.usage = prior.Evidence.send(self, confirm=seal)
        self.six = self.root / seal
        self.request = dict(self.current, usageRelease=prior.NEW, usageSeal=seal)
        for mock in (self.history, self.bind, self.assemble, self.program, self.badge, self.script, self.inject):
            mock.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.request, **extra), self.guard, self.bind)

    def test_replay_once_and_seal_only_new_observer(self):
        self.prepare()
        self.assertEqual(app.FIELDS, app.usage.FIELDS | {"usageRelease", "usageSeal"})
        preview = self.send()
        self.assertEqual(self.history.call_args_list, [
            call(prior.NEW, NEW), call(prior.prior.NEW, prior.NEW),
            call(prior.controls.NEW, prior.prior.NEW), call(prior.controls.OLD, prior.controls.NEW)])
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.program.assert_called_once_with(b"observer")
        self.badge.assert_called_once_with(b"input")
        self.script.assert_called_once_with(self.old["scene"], self.ids, self.current["usage"], "8"*64)
        self.inject.assert_called_once_with(b"badges", b"driver")
        self.attach.assert_called_once_with(b"active")
        self.assertFalse(self.gate.exists())
        self.visit.assert_not_awaited()
        previous = json.loads((self.six / "manifest.json").read_bytes())
        files = dict(previous["files"], observer=h.sha(b"passage"))
        raw = h.canonical(dict(previous, release=NEW, scope="room-gate", files=files,
                               usageRelease=prior.NEW, usageSeal=self.six.name))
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
        self.assertEqual([self.assemble.call_count, self.inject.call_count, self.attach.call_count], [3]*3)
        self.visit.assert_awaited_once_with(*self.assets[:2], b"passage", self.ids, self.points)
        for run in (self.display, self.mouse, self.run, self.exercise):
            run.assert_awaited_once()
        folder = self.gate / seal
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.gate / claim).read_text(), seal)
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        self.assertEqual({p.name for p in folder.iterdir()},
                         prior.controls.BASE | {f"{n}-{i}.png" for n in (32, 48) for i in range(7)})
        for row, (_, pictures) in zip(out["views"], self.shots, strict=True):
            self.assertEqual(row["sample"]["input"], COUNTS)
            self.assertEqual(row["frames"], [h.sha(pic) for pic in pictures])
        self.assertEqual(prior.Evidence.send(self, audit=self.six.name), dict(self.usage, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.visit.assert_awaited_once()

    def test_refuse_blocked_usage_even_if_audit_is_verified(self):
        self.route[0] = "ROOM_USE_TRAVEL_A", None
        self.prepare()
        self.assertTrue(self.usage["verified"])
        self.assertEqual(self.usage["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.attach.assert_not_called()
        self.visit.assert_not_awaited()
        self.assertFalse(self.gate.exists())

    def test_plan_and_both_observers_are_pinned(self):
        self.prepare()
        for bad in (dict(door=[5, 6]), dict(usageSeal="1"*64), dict(usageRelease="2"*40),
                    dict(usageRelease=NEW),
                    dict(usageProof="3"*64), dict(ids=self.ids[::-1]), dict(points=self.points[::-1]),
                    dict(confirm="1"*64, audit="1"*64)):
            with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                self.send(**bad)
        for key in ("usageRelease", "usageSeal"):
            req = self.request.copy()
            del req[key]
            with self.assertRaisesRegex(ValueError, "ROOM_INPUT"):
                app.handoff(self.home, "demo", NEW, req, self.guard, self.bind)
        self.inject.return_value = b"drift"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send()
        self.attach.assert_not_called()
        self.inject.return_value = b"active"
        self.attach.return_value = b"active"
        with self.assertRaisesRegex(ValueError, "ROOM_PROGRAM"):
            self.send()
        self.attach.return_value = b"passage"
        seal = self.send()["seal"]
        self.attach.return_value = b"replaced"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(confirm=seal)
        self.assertFalse(self.gate.exists())
        self.visit.assert_not_awaited()

    def test_confirm_and_audit_recheck_four_stages(self):
        self.prepare()
        seal = self.send()["seal"]
        files = [self.previous / "32.png", self.folder / "48-4.png", self.last / "32-2.png",
                 *self.root.glob("*.claim"), *self.six.iterdir()]
        for stage in ("confirm", "audit"):
            for path in files:
                data = path.read_bytes()
                path.write_bytes(data + b"x")
                with self.subTest(stage=stage, path=path.name), self.assertRaises(ValueError):
                    self.send(**{stage: seal})
                path.write_bytes(data)
            if stage == "confirm":
                self.assertFalse(self.gate.exists())
                self.send(confirm=seal)
        self.visit.assert_awaited_once()

    def test_incomplete_frames_or_wrong_arrival_count_block(self):
        self.prepare()
        (sample, pics), (other, rest) = self.shots
        self.shots[0] = sample, pics[:-1]
        self.shots[1] = dict(other, input=dict(COUNTS, arrivals=6)), rest
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual([v["code"] for v in out["views"]], ["ROOM_PNG", "ROOM_COUNTS"])
        self.assertEqual({p.name for p in (self.gate / seal).iterdir()}, prior.controls.BASE)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_rehashed_reused_last_frame(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.gate / seal
        copied = (folder / "32-5.png").read_bytes()
        (folder / "32-6.png").write_bytes(copied)
        report = folder / "report.json"
        obj = json.loads(report.read_bytes())
        obj["views"][0]["frames"][6] = h.sha(copied)
        raw = h.canonical(obj)
        report.write_bytes(raw)
        (folder / "receipt.sha256").write_text(h.sha(raw))
        with self.assertRaisesRegex(ValueError, "ROOM_GATE_AFTER"):
            self.send(audit=seal)
        self.visit.assert_awaited_once()

    def test_last_frame_and_rehashed_counters(self):
        self.prepare()
        self.shots[0] = "ROOM_USE_ENTER_F", None
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        folder = self.gate / seal
        self.assertEqual({p.name for p in folder.iterdir()},
                         prior.controls.BASE | {f"48-{i}.png" for i in range(7)})
        path = folder / "48-6.png"
        data = path.read_bytes()
        path.write_bytes((folder / "48-5.png").read_bytes())
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(audit=seal)
        path.write_bytes(data)
        report = folder / "report.json"
        original = report.read_bytes()
        for altered in (dict(opened=0), dict(entered=True), dict(secondModel=0), dict(picks=5)):
            obj = json.loads(original)
            obj["views"][1]["sample"]["input"].update(altered)
            raw = h.canonical(obj)
            report.write_bytes(raw)
            (folder / "receipt.sha256").write_text(h.sha(raw))
            with self.subTest(changed=altered), self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
                self.send(audit=seal)
        self.visit.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
