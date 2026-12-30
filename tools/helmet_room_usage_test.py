"""Synthetic evidence chain for the sealed five-click route. No page or browser."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_emblems_test as prior  # noqa: E402
import helmet_room_usage as app  # noqa: E402

h, controls = app.h, prior.prior
NEW = "7"*40
COUNTS = dict(trusted=5, picks=5, approaches=5, moves=5, restores=5,
              rejected=2, resizes=2, removed=1, arrivals=5)


class Evidence(unittest.TestCase):
    def setUp(self):
        prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.root = self.base / "room-usage"
        self.script = self.enterContext(patch.object(app.actions, "script", return_value=b"driver"))
        self.inject = self.enterContext(patch.object(app.actions, "program", return_value=b"active"))
        # The first frame can recur across both rejections. The emblem ledger
        # must still apply its own stricter uniqueness rules to its five frames.
        self.route = [(dict(draw=sample["draw"], input=COUNTS), (pics[0],)*3 + pics[1:4])
                      for sample, pics in self.frames]
        self.exercise = self.enterContext(patch.object(app.actions, "run", AsyncMock(return_value=self.route)))

    def prepare(self):
        seal = prior.Evidence.send(self)["seal"]
        self.emblems = prior.Evidence.send(self, confirm=seal)
        self.last = self.directory / seal
        self.current = dict(self.payload, emblemsRelease=prior.NEW, emblemsSeal=seal,
                            usage={"page": "private-handler"}, usageProof="8"*64)
        for mock in (self.history, self.bind, self.assemble, self.program, self.badge):
            mock.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.current, **extra), self.guard, self.bind)

    def test_replay_and_scope(self):
        self.prepare()
        self.assertEqual((len(app.FIELDS), app.LIMIT), (22, 12_000_000))
        preview = self.send()
        self.assertEqual(self.history.call_args_list, [
            call(prior.NEW, NEW), call(controls.NEW, prior.NEW), call(controls.OLD, controls.NEW)])
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.program.assert_called_once_with(b"observer")
        self.badge.assert_called_once_with(b"input")
        self.script.assert_called_once_with(self.old["scene"], self.ids, self.current["usage"], "8"*64)
        self.inject.assert_called_once_with(b"badges", b"driver")
        self.assertFalse(self.root.exists())
        self.exercise.assert_not_awaited()
        old = json.loads((self.last / "manifest.json").read_bytes())
        files = dict(old["files"], observer=h.sha(b"active"))
        raw = h.canonical(dict(old, release=NEW, scope="room-usage", files=files,
                               emblemsRelease=prior.NEW, emblemsSeal=self.last.name, usageProof="8"*64))
        seal = h.sha(raw)
        self.assertEqual(preview["seal"], seal)
        self.assertFalse(preview["executed"])
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "observed")
        self.assertTrue(out["current"] and out["verified"] and out["privateOnly"])
        self.assertFalse(out["readOnly"] or out["accepted"] or out["submitted"])
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        self.assertEqual(self.assemble.call_count, 3)
        self.assertEqual(self.script.call_count, 3)
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        self.exercise.assert_awaited_once_with(*self.assets[:2], b"active", self.ids, self.points)
        for mock in (self.display, self.mouse, self.run):
            mock.assert_awaited_once()
        folder = self.root / seal
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        self.assertEqual((self.root / (h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim")).read_text(), seal)
        self.assertEqual({p.name for p in folder.iterdir()},
                         controls.BASE | {f"{n}-{i}.png" for n in (32, 48) for i in range(6)})
        for row, (_, pics) in zip(out["views"], self.route, strict=True):
            self.assertEqual(row["frames"], [h.sha(pic) for pic in pics])
            self.assertEqual(row["sample"]["input"], COUNTS)
        for p in folder.iterdir():
            self.assertEqual((p.stat().st_mode & 0o777, p.stat().st_nlink), (0o600, 1))
            for marker in (b"private-handler", b"private-value", b"sampleA", h.canonical(self.points)):
                self.assertNotIn(marker, p.read_bytes())
        self.assertEqual(prior.Evidence.send(self, audit=self.last.name), dict(self.emblems, readOnly=True))

    def test_wrong_history_and_parameters(self):
        self.prepare()
        for field in ("emblemsRelease", "emblemsSeal", "usage", "usageProof"):
            req = self.current.copy()
            del req[field]
            with self.subTest(missing=field), self.assertRaisesRegex(ValueError, "ROOM_INPUT"):
                app.handoff(self.home, "demo", NEW, req, self.guard, self.bind)
        for bad in (dict(extra=1), dict(confirm="a"*64, audit="a"*64), dict(emblemsSeal="0"*64),
                    dict(emblemsRelease="1"*40), dict(controlsSeal="2"*64), dict(roomSeal="3"*64),
                    dict(usageProof="A"*64), dict(scene="different"), dict(ids=self.ids[::-1])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        self.script.assert_not_called()
        self.script.side_effect = ValueError("ROOM_ACTION_PROOF")
        with self.assertRaisesRegex(ValueError, "ROOM_ACTION_PROOF"):
            self.send(usage={"page": "changed"})
        self.inject.assert_not_called()
        self.script.side_effect = None
        self.inject.return_value = b"badges"
        with self.assertRaisesRegex(ValueError, "ROOM_PROGRAM"):
            self.send()
        self.assertFalse(self.root.exists())
        self.exercise.assert_not_awaited()

    def test_emblem_exclusions_still_apply(self):
        sample, pics = self.frames[0]
        self.frames[0] = sample, (*pics[:-1], pics[0])
        self.prepare()
        self.assertEqual(self.emblems["status"], "blocked")
        self.assertEqual(self.emblems["views"][0]["code"], "ROOM_EMBLEM_FRAMES")
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.script.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_all_history_checked_before_confirm_and_audit(self):
        self.prepare()
        seal = self.send()["seal"]
        paths = [self.previous / "32.png", self.folder / "48-3.png",
                 *self.directory.glob("*.claim"), *self.last.iterdir()]
        for stage in ("confirm", "audit"):
            for path in paths:
                before = path.read_bytes()
                path.write_bytes(before + b"x")
                with self.subTest(stage=stage, path=path.name), self.assertRaises(ValueError):
                    self.send(**{stage: seal})
                path.write_bytes(before)
            if stage == "confirm":
                self.assertFalse(self.root.exists())
                self.send(confirm=seal)
        self.exercise.assert_awaited_once()

    def test_new_action_proof_cannot_bypass_claim(self):
        self.prepare()
        seal = self.send()["seal"]
        changed = dict(usageProof="9"*64)
        other = self.send(**changed)["seal"]
        self.assertNotEqual(other, seal)
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(**changed, confirm=seal)
        self.assertFalse(self.root.exists())
        self.send(confirm=seal)
        for request in (dict(confirm=seal), dict(changed, confirm=other)):
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.send(**request)
        self.exercise.assert_awaited_once()

    def test_wrong_count_and_frame_size_do_not_write_partial_evidence(self):
        self.prepare()
        left, right = self.route
        self.route[0] = dict(left[0], input=dict(COUNTS, removed=True)), left[1]
        self.route[1] = right[0], right[1][:-1]
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual([v["code"] for v in out["views"]], ["ROOM_COUNTS", "ROOM_PNG"])
        self.assertEqual({p.name for p in (self.root / seal).iterdir()}, controls.BASE)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_one_view_failed_other_audited(self):
        self.prepare()
        self.route[0] = "ROOM_USE_MOVE_D", None
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual(out["views"][0]["code"], "ROOM_USE_MOVE_D")
        self.assertEqual({p.name for p in (self.root / seal).iterdir()},
                         controls.BASE | {f"48-{i}.png" for i in range(6)})
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        folder = self.root / seal
        last = folder / "48-5.png"
        data = last.read_bytes()
        last.write_bytes((folder / "48-2.png").read_bytes())
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(audit=seal)
        last.write_bytes(data)
        report = folder / "report.json"
        obj = json.loads(report.read_bytes())
        obj["views"][1]["sample"]["input"]["rejected"] = 1
        raw = h.canonical(obj)
        report.write_bytes(raw)
        (folder / "receipt.sha256").write_text(h.sha(raw))
        with self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
            self.send(audit=seal)
        self.exercise.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
