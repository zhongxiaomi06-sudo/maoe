"""Independent small-window evidence on a synthetic, retained story."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_compact as app  # noqa: E402
import helmet_room_story_test as prior  # noqa: E402
from helmet_room_ending_test import rewrite  # noqa: E402

h = app.h
NEW = "1"*40


class Routes(unittest.TestCase):
    def test_fixed_eight_taps_and_half_pixels_round_up(self):
        points = [
            [[222, 333], [300, 224], [659, 415], [705, 75]],
            [[444, 555], [6, 3], [575, 648], [1201, 279]],
        ]
        self.assertEqual(app.VIEWS, ((1280, 720), (1440, 900)))
        self.assertEqual(app._taps(points), (
            ((618, 389), (661, 70), (281, 210), (618, 389), (661, 70),
             (658, 264), (700, 464), (281, 210)),
            ((431, 540), (901, 233), (5, 3), (431, 540), (901, 233),
             (741, 333), (788, 583), (5, 3)),
        ))


class Evidence(unittest.TestCase):
    def setUp(self):
        prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.compact = self.base / "room-compact"
        self.enterContext(patch.dict(app.play._TARGET, {
            (32, 24): ((16, 12), (24, 12)), (48, 36): ((24, 18), (36, 18)),
        }))
        self.results = [(prior.COUNTS.copy(), tuple(prior.fixture.picture(s, i)
                                                   for i in range(10))) for s in app.VIEWS]
        self.drive = self.enterContext(patch.object(app.play, "_drive",
                                                    AsyncMock(return_value=self.results)))

    def prepare(self):
        seal = prior.Evidence.send(self)["seal"]
        self.old_report = prior.Evidence.send(self, confirm=seal)
        self.previous_room = self.story / seal
        self.job = dict(self.job121, storyRelease=prior.NEW, storySeal=seal)
        self.history.reset_mock()
        self.bind.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.job, **extra), self.guard, self.bind)

    def test_new_claim_same_archive_and_unmodified_history(self):
        self.prepare()
        old = self.trials / self.old_report["trial"]
        saved = {p: p.read_bytes() for p in (*old.iterdir(), *self.previous_room.iterdir())}
        preview = self.send()
        self.assertEqual(app.FIELDS, prior.app.FIELDS | {"storyRelease", "storySeal"})
        self.assertEqual(self.history.call_args_list[0], call(prior.NEW, NEW))
        self.assertFalse(self.compact.exists() or preview["retained"] or preview["executed"])
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(preview["scope"], "room-compact")
        self.drive.assert_not_awaited()
        old_info = json.loads(saved[self.previous_room / "manifest.json"])
        taps = app._taps(self.points)
        raw = h.canonical(dict(old_info, release=NEW, scope="room-compact", views=app.VIEWS,
                               storyRelease=prior.NEW, storySeal=self.previous_room.name,
                               storyTrial=old.name, taps=h.sha(h.canonical(taps))))
        seal = preview["seal"]
        self.assertEqual(seal, h.sha(raw))
        report = self.send(confirm=seal)
        self.assertEqual(report["status"], "observed")
        self.assertTrue(report["retained"] and report["verified"] and report["current"])
        self.assertFalse(report["accepted"] or report["submitted"] or report["rightsVerified"])
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
        self.assertEqual((self.compact / seal / "manifest.json").read_bytes(), raw)
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.compact / claim).read_text(), seal)
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        trial = self.trials / report["trial"]
        self.assertNotEqual(old, trial)
        self.assertEqual(saved[old / "game.zip"], (trial / "game.zip").read_bytes())
        receipt = json.loads((trial / "receipt.json").read_bytes())
        self.assertEqual(receipt["scope"], "room-compact")
        self.assertEqual(receipt["seal"], seal)
        self.assertEqual(receipt["files"], old_info["files"])
        for size, row, (_, pics) in zip(app.VIEWS, report["views"], self.results, strict=True):
            self.assertEqual((row["width"], row["height"]), size)
            self.assertEqual(row["sample"], prior.COUNTS)
            self.assertEqual(row["frames"], [h.sha(p) for p in pics])
        self.assertEqual(prior.Evidence.send(self, audit=self.previous_room.name),
                         dict(self.old_report, readOnly=True))
        self.assertTrue(all(p.read_bytes() == b for p, b in saved.items()))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.play.assert_awaited_once()
        self.drive.assert_awaited_once_with(self.files, app.VIEWS, taps)

    def test_both_old_views_must_have_succeeded(self):
        self.results10[0] = "ROOM_PLAY_BOOT", None
        self.prepare()
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.assertFalse(self.compact.exists() or self.trials.exists())
        self.drive.assert_not_awaited()

    def test_verify_original_plan_frames_and_retained_bytes_before_claim(self):
        self.prepare()
        seal = self.send()["seal"]
        for extra in (dict(storySeal="a"*64), dict(storyRelease=NEW),
                      dict(points=self.points[::-1]), dict(views=app.VIEWS),
                      dict(taps=[]), dict(confirm=seal, audit=seal)):
            with self.subTest(field=next(iter(extra))), self.assertRaises(ValueError):
                self.send(**extra)
        self.build.return_value = dict(self.files, **{"story.js": b"void 1"})
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(confirm=seal)
        self.build.return_value = self.files
        old_trial = self.trials / self.old_report["trial"]
        for path in (*self.previous_room.iterdir(), *old_trial.iterdir()):
            data = path.read_bytes()
            path.write_bytes(data + b"x")
            with self.subTest(file=path.name), self.assertRaises(ValueError):
                self.send(confirm=seal)
            path.write_bytes(data)
        self.assertFalse(self.compact.exists())
        self.drive.assert_not_awaited()

    def test_partial_failure_is_auditable_but_not_retried_or_retained(self):
        self.prepare()
        self.results[0] = "ROOM_PLAY_TAP_F", None
        seal = self.send()["seal"]
        report = self.send(confirm=seal)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["views"][0]["code"], "ROOM_PLAY_TAP_F")
        self.assertFalse(report["retained"])
        self.assertEqual(len(report["views"][1]["frames"]), 10)
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
        self.assertEqual([p.name for p in self.trials.iterdir()], [self.old_report["trial"]])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.drive.assert_awaited_once()

    def test_audit_checks_local_counts_pictures_and_both_archives(self):
        self.prepare()
        seal = self.send()["seal"]
        report = self.send(confirm=seal)
        folder = self.compact / seal
        for path in (folder / "1280-6.png", folder / "1440-8.png",
                     self.trials / self.old_report["trial"] / "game.zip",
                     self.trials / report["trial"] / "game.zip"):
            data = path.read_bytes()
            path.write_bytes(data + b"x")
            with self.subTest(file=path.name), self.assertRaises(ValueError):
                self.send(audit=seal)
            path.write_bytes(data)
        original = (folder / "report.json").read_bytes()
        for key in ("rejected", "entered", "meshHit", "ended", "restarted", "trusted"):
            record = json.loads(original)
            record["views"][1]["sample"][key] -= 1
            rewrite(folder, record)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
                self.send(audit=seal)
        self.drive.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
