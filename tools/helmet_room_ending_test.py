"""Synthetic receipt chain for the eighth room frame. No real page or browser."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_ending as app  # noqa: E402
import helmet_room_garden_test as prior  # noqa: E402

h, fixture = app.h, prior.emblems
NEW = "4"*40
COUNTS = dict(trusted=7, picks=7, approaches=7, moves=7, restores=7, rejected=2,
              resizes=2, removed=1, arrivals=6, opened=1, entered=1, secondModel=1,
              hedge=1, hedgeDrawn=1, ended=1)


def rewrite(folder, report):
    raw = h.canonical(report)
    (folder / "report.json").write_bytes(raw)
    (folder / "receipt.sha256").write_text(h.sha(raw))


class Evidence(unittest.TestCase):
    def setUp(self):
        prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.ending = self.base / "room-ending"
        self.finish = self.enterContext(patch.object(app.meet, "program", return_value=b"ending"))
        # All seven early captures intentionally match the previous run.
        self.results8 = [(dict(draw=sample["draw"], input=COUNTS), (*pics, fixture.picture(size, 99)))
                         for size, (sample, pics) in zip(fixture.view.VIEWS, self.changed, strict=True)]
        self.meet = self.enterContext(patch.object(app.meet, "run", AsyncMock(return_value=self.results8)))

    def prepare(self):
        seal = prior.Evidence.send(self)["seal"]
        self.grown = prior.Evidence.send(self, confirm=seal)
        self.earlier = self.garden / seal
        self.plan = dict(self.job, gardenRelease=prior.NEW, gardenSeal=seal)
        for mock in (self.history, self.bind, self.assemble, self.attach, self.enhance):
            mock.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.plan, **extra), self.guard, self.bind)

    def test_previous_garden_allowed_new_endpoint_required(self):
        self.prepare()
        self.assertEqual(app.FIELDS, app.garden.FIELDS | {"gardenRelease", "gardenSeal"})
        preview = self.send()
        self.assertEqual(self.history.call_count, 6)
        self.assertEqual(self.history.call_args_list[0], call(prior.NEW, NEW))
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.attach.assert_called_once_with(b"active")
        self.enhance.assert_called_once_with(b"passage")
        self.finish.assert_called_once_with(b"garden")
        self.assertFalse(self.ending.exists())
        self.meet.assert_not_awaited()
        old = json.loads((self.earlier / "manifest.json").read_bytes())
        files = dict(old["files"], observer=h.sha(b"ending"))
        raw = h.canonical(dict(old, release=NEW, scope="room-ending", files=files,
                               gardenRelease=prior.NEW, gardenSeal=self.earlier.name))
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
        self.assertEqual([self.assemble.call_count, self.enhance.call_count, self.finish.call_count], [3]*3)
        self.meet.assert_awaited_once_with(*self.assets[:2], b"ending", self.ids, self.points)
        for run in (self.display, self.mouse, self.run, self.exercise, self.visit, self.paint):
            run.assert_awaited_once()
        folder = self.ending / seal
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.ending / claim).read_text(), seal)
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        for row, earlier in zip(out["views"], self.grown["views"], strict=True):
            self.assertEqual(row["sample"]["input"], COUNTS)
            self.assertEqual(row["frames"][:-1], earlier["frames"])
            self.assertNotIn(row["frames"][-1], earlier["frames"])
            self.assertEqual(len(row["frames"]), 8)
        self.assertEqual(prior.Evidence.send(self, audit=self.earlier.name), dict(self.grown, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.meet.assert_awaited_once()

    def test_requires_successful_garden(self):
        self.changed[1] = "ROOM_HEDGE_DRAW", None
        self.prepare()
        self.assertTrue(self.grown["verified"])
        self.assertEqual(self.grown["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.finish.assert_not_called()
        self.meet.assert_not_awaited()
        self.assertFalse(self.ending.exists())

    def test_history_program_and_plan_are_pinned(self):
        self.prepare()
        for key in ("gardenRelease", "gardenSeal"):
            plan = self.plan.copy()
            del plan[key]
            with self.assertRaisesRegex(ValueError, "ROOM_INPUT"):
                app.handoff(self.home, "demo", NEW, plan, self.guard, self.bind)
        for bad in (dict(endpoint=[5, 6]), dict(gardenRelease=NEW), dict(gardenRelease="1"*40),
                    dict(gardenSeal="2"*64), dict(gardenSeal="A"*64), dict(gateSeal="3"*64),
                    dict(points=self.points[::-1]), dict(audit="0"*64, confirm="0"*64)):
            with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                self.send(**bad)
        self.enhance.return_value = b"changed"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send()
        self.finish.assert_not_called()
        self.enhance.return_value = b"garden"
        self.finish.return_value = b"garden"
        with self.assertRaisesRegex(ValueError, "ROOM_PROGRAM"):
            self.send()
        self.finish.return_value = b"ending"
        seal = self.send()["seal"]
        self.finish.return_value = b"changed"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(confirm=seal)
        self.assertFalse(self.ending.exists())
        self.meet.assert_not_awaited()

    def test_all_history_rechecked_and_original_garden_exclusion_preserved(self):
        self.prepare()
        seal = self.send()["seal"]
        paths = [self.previous / "32.png", self.folder / "48-4.png", self.last / "32-4.png",
                 self.six / "48-5.png", self.seven / "32-6.png", self.earlier / "48-6.png",
                 self.earlier / "receipt.sha256", *self.garden.glob("*.claim")]
        for stage in ("confirm", "audit"):
            for path in paths:
                data = path.read_bytes()
                path.write_bytes(data + b"x")
                with self.subTest(stage=stage, path=path.name), self.assertRaises(ValueError):
                    self.send(**{stage: seal})
                path.write_bytes(data)
            if stage == "confirm":
                self.assertFalse(self.ending.exists())
                self.send(confirm=seal)
        copied = (self.seven / "48-6.png").read_bytes()
        (self.earlier / "48-6.png").write_bytes(copied)
        old = json.loads((self.earlier / "report.json").read_bytes())
        old["views"][1]["frames"][-1] = h.sha(copied)
        rewrite(self.earlier, old)
        with self.assertRaisesRegex(ValueError, "ROOM_GARDEN_PRIOR"):
            self.send(audit=seal)
        self.meet.assert_awaited_once()

    def test_each_of_last_two_frames_must_be_new(self):
        self.prepare()
        (a, first), (b, second) = self.results8
        self.results8[0] = a, (*first[:6], first[0], first[7])
        self.results8[1] = b, (*second[:7], second[6])
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual([v["code"] for v in out["views"]], ["ROOM_ENDING_REPEAT"]*2)
        self.assertEqual({p.name for p in (self.ending / seal).iterdir()}, fixture.prior.BASE)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_only_complete_views_retained(self):
        self.prepare()
        sample, pics = self.results8[0]
        self.results8[0] = sample, pics[:7]
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual(out["views"][0]["code"], "ROOM_PNG")
        self.assertEqual({p.name for p in (self.ending / seal).iterdir()},
                         fixture.prior.BASE | {f"48-{i}.png" for i in range(8)})
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_audit_rejects_rehashed_frame_or_counts(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.ending / seal
        report = (folder / "report.json").read_bytes()
        for index, earlier in ((6, 5), (7, 0), (7, 6)):
            path = folder / f"48-{index}.png"
            original = path.read_bytes()
            copied = (folder / f"48-{earlier}.png").read_bytes()
            path.write_bytes(copied)
            obj = json.loads(report)
            obj["views"][1]["frames"][index] = h.sha(copied)
            rewrite(folder, obj)
            with self.subTest(index=index, earlier=earlier):
                with self.assertRaisesRegex(ValueError, "ROOM_ENDING_REPEAT"):
                    self.send(audit=seal)
            path.write_bytes(original)
        for altered in (dict(arrivals=5), dict(arrivals=7), dict(ended=True),
                        dict(ended=0), dict(hedgeDrawn=0), dict(restores=6)):
            obj = json.loads(report)
            obj["views"][1]["sample"]["input"].update(altered)
            rewrite(folder, obj)
            with self.subTest(change=altered), self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
                self.send(audit=seal)
        self.meet.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
