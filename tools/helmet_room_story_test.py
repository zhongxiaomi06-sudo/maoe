"""Synthetic assembly, private ZIP registration and read-only story replay."""

from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_endpoint_test as prior  # noqa: E402
import helmet_room_story as app  # noqa: E402

h, fixture = app.h, prior.prior.fixture
NEW = "2"*40
COUNTS = dict(trusted=8, picks=8, moves=8, restores=8, arrivals=7, rejected=2,
              opened=1, entered=1, ended=1, meshHit=1, cleared=1, results=1,
              restarted=1, released=2, boots=2)


def package():
    files = {"index.html": b'<!doctype html><title>Demo</title><script src="./story.js"></script>',
             "story.js": b"void 0", "three.txt": b"sample one", "meshopt.txt": b"sample two"}
    files.update({f"r/{n}.txt": str(n).encode() for n in range(20)})
    return files


@contextmanager
def sandbox(temporary=tempfile.TemporaryDirectory):
    # Use the real trial store with its exact private root name.
    with temporary() as tmp:
        store = Path(tmp) / ".maoe-independent"
        store.mkdir(mode=0o700)
        yield store


class Evidence(unittest.TestCase):
    def setUp(self):
        with patch.object(tempfile, "TemporaryDirectory", sandbox):
            prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.story = self.base / "room-story"
        self.trials = self.base / "trials"
        self.files = package()
        self.build = self.enterContext(patch.object(app.play, "assemble", return_value=self.files))
        self.results10 = [(COUNTS.copy(), (*pics, pics[0], pics[3])) for _, pics in self.fixed]
        self.play = self.enterContext(patch.object(app.play, "run", AsyncMock(return_value=self.results10)))

    def prepare(self):
        seal = prior.Evidence.send(self)["seal"]
        self.endpoint_report = prior.Evidence.send(self, confirm=seal)
        self.previous_story = self.endpoint / seal
        self.job121 = dict(self.payload120, endpointRelease=prior.NEW, endpointSeal=seal)
        for mock in (self.history, self.bind, self.assemble, self.enhance, self.finish, self.wrap):
            mock.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.job121, **extra), self.guard, self.bind)

    def confirmed(self):
        self.prepare()
        seal = self.send()["seal"]
        return self.send(confirm=seal)

    def test_no_claim_or_run_without_capture_space(self):
        self.prepare()
        seal = self.send()["seal"]
        with patch.object(app.os, "statvfs") as stats:
            stats.return_value.f_bavail = 0
            stats.return_value.f_frsize = 4096
            with self.assertRaisesRegex(ValueError, "ROOM_PLAY_SPACE"):
                self.send(confirm=seal)
        self.assertFalse(list(self.story.iterdir()))
        self.play.assert_not_called()
        self.assertFalse(self.trials.exists())

    def test_private_round_trip_and_exact_manifest(self):
        self.prepare()
        self.assertEqual(app.FIELDS, app.endpoint.FIELDS | {"endpointRelease", "endpointSeal"})
        preview = self.send()
        self.assertEqual(self.history.call_count, 8)
        self.assertEqual(self.history.call_args_list[0], call(prior.NEW, NEW))
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.wrap.assert_called_once_with(b"garden")
        self.build.assert_called_once_with((*self.assets[:2], b"visitor"), self.old["decoder"])
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["executed"] or preview["retained"])
        self.assertFalse(self.story.exists() or self.trials.exists())
        self.play.assert_not_awaited()
        old = json.loads((self.previous_story / "manifest.json").read_bytes())
        blob = h.archive.package(self.files)
        files = h.fingerprint(self.files)
        raw = h.canonical(dict(old, scope="room-story", release=NEW, endpointRelease=prior.NEW,
                               endpointSeal=self.previous_story.name, endpointFiles=old["files"],
                               files=files, zip=h.sha(blob), bytes=len(blob)))
        seal = h.sha(raw)
        self.assertEqual((preview["seal"], preview["sha256"], preview["bytes"], preview["files"]),
                         (seal, h.sha(blob), len(blob), 24))
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "observed")
        self.assertTrue(out["privateOnly"] and out["retained"] and out["verified"] and out["current"])
        self.assertFalse(out["readOnly"] or out["rightsVerified"] or out["accepted"] or out["submitted"])
        self.assertEqual(out["modelCalls"], 0)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        self.assertEqual([self.assemble.call_count, self.build.call_count], [3, 3])
        self.play.assert_awaited_once_with(self.files, self.ids, self.points)
        self.walk.assert_awaited_once()
        folder = self.story / seal
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.story / claim).read_text(), seal)
        self.assertEqual({p.name for p in folder.iterdir()},
                         fixture.prior.BASE | {f"{w}-{i}.png" for w in (32, 48) for i in range(10)})
        for row, (_, pictures) in zip(out["views"], self.results10, strict=True):
            self.assertEqual(row["sample"], COUNTS)
            self.assertEqual(row["frames"], [h.sha(p) for p in pictures])
            self.assertEqual(row["frames"][0], row["frames"][8])
        trial = self.trials / out["trial"]
        self.assertEqual({p.name for p in trial.iterdir()}, {"game.zip", "receipt.json"})
        self.assertEqual((trial / "game.zip").read_bytes(), blob)
        receipt = (trial / "receipt.json").read_bytes()
        self.assertEqual(h.sha(receipt), out["trial"])
        info = json.loads(receipt)
        self.assertEqual(info["seal"], seal)
        self.assertEqual(info["files"], files)
        self.assertEqual(info["observation"], h.sha((folder / "report.json").read_bytes()))
        for p in [*folder.iterdir(), *trial.iterdir()]:
            self.assertEqual((p.stat().st_mode & 0o777, p.stat().st_nlink), (0o600, 1))
            for marker in (b"private-handler", b"private-value", b"sampleA"):
                self.assertNotIn(marker, p.read_bytes())
        self.assertEqual(prior.Evidence.send(self, audit=self.previous_story.name),
                         dict(self.endpoint_report, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.play.assert_awaited_once()

    def test_blocked_endpoint_stops_before_packaging(self):
        self.fixed[1] = "ROOM_VISITOR_PICK", None
        self.prepare()
        self.assertEqual(self.endpoint_report["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.build.assert_not_called()
        self.play.assert_not_awaited()
        self.assertFalse(self.story.exists() or self.trials.exists())

    def test_reject_changed_history_program_or_request(self):
        self.prepare()
        for name in ("endpointRelease", "endpointSeal"):
            job = self.job121.copy()
            del job[name]
            with self.assertRaisesRegex(ValueError, "ROOM_INPUT"):
                app.handoff(self.home, "demo", NEW, job, self.guard, self.bind)
        for bad in (dict(extra=0), dict(endpointRelease=NEW), dict(endpointRelease="1"*40),
                    dict(endpointSeal="a"*64), dict(endingSeal="b"*64), dict(decoder="changed"),
                    dict(points=self.points[::-1]), dict(audit="1"*64, confirm="1"*64)):
            with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                self.send(**bad)
        self.wrap.return_value = b"drift"
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send()
        self.build.assert_not_called()
        self.assertFalse(self.story.exists() or self.trials.exists())

    def test_invalid_or_changed_package_fails_before_claim(self):
        self.prepare()
        seal = self.send()["seal"]
        for required in ("story.js", "three.txt", "meshopt.txt", "index.html"):
            changed = self.files.copy()
            changed["extra.txt"] = changed.pop(required)
            self.build.return_value = changed
            with self.subTest(required=required), self.assertRaisesRegex(ValueError, "ROOM_STORY_FILES"):
                self.send()
        self.build.return_value = dict(self.files, extra=b"x")
        with self.assertRaisesRegex(ValueError, "ROOM_STORY_FILES"):
            self.send()
        self.build.return_value = self.files
        self.files["index.html"] = b'<!doctype html><script src="./absent.js"></script>'
        with self.assertRaisesRegex(ValueError, "MISSING_ASSET"):
            self.send()
        self.build.return_value = dict(package(), **{"story.js": b"void 1"})
        with self.assertRaisesRegex(ValueError, "ROOM_CHANGED"):
            self.send(confirm=seal)
        self.play.assert_not_awaited()
        self.assertFalse(self.story.exists() or self.trials.exists())

    def test_failed_view_retains_only_successful_frames_and_cannot_retry(self):
        self.results10[0] = "ROOM_STORY_RESTART", None
        out = self.confirmed()
        self.assertEqual(out["status"], "blocked")
        self.assertFalse(out["retained"] or self.trials.exists())
        self.assertNotIn("trial", out)
        self.assertEqual(out["views"][0]["code"], "ROOM_STORY_RESTART")
        seal = out["seal"]
        self.assertEqual({p.name for p in (self.story / seal).iterdir()},
                         fixture.prior.BASE | {f"48-{i}.png" for i in range(10)})
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.play.assert_awaited_once()
        self.assertFalse(self.trials.exists())

    def test_strict_counts_and_frame_count(self):
        (a, first), (b, second) = self.results10
        self.results10[0] = dict(a, cleared=True), first
        self.results10[1] = b, second[:9]
        out = self.confirmed()
        self.assertEqual([row["code"] for row in out["views"]], ["ROOM_COUNTS", "ROOM_PNG"])
        self.assertFalse(self.trials.exists())
        self.assertEqual({p.name for p in (self.story / out["seal"]).iterdir()}, fixture.prior.BASE)

    def test_restart_and_final_action_are_visible(self):
        (a, first), (b, second) = self.results10
        self.results10[0] = a, (*first[:8], first[7], first[9])
        self.results10[1] = b, (*second[:9], second[8])
        out = self.confirmed()
        self.assertEqual([row["code"] for row in out["views"]], ["ROOM_STORY_REPEAT"]*2)
        self.assertFalse(self.trials.exists())

    def test_binding_change_after_observation_prevents_trial(self):
        self.prepare()
        seal = self.send()["seal"]
        def check_guard():
            if (self.story / seal / "report.json").exists():
                raise ValueError("BINDING")
        self.guard.side_effect = check_guard
        with self.assertRaisesRegex(ValueError, "BINDING"):
            self.send(confirm=seal)
        self.guard.side_effect = None
        self.assertFalse(self.trials.exists())
        with self.assertRaises(ValueError):
            self.send(audit=seal)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.assertFalse(self.trials.exists())
        self.play.assert_awaited_once()

    def test_recheck_earlier_receipts_and_exact_trial_bytes(self):
        self.prepare()
        seal = self.send()["seal"]
        paths = [self.previous / "32.png", self.folder / "48-3.png", self.last / "32-4.png",
                 self.six / "48-5.png", self.seven / "32-6.png", self.earlier / "48-6.png",
                 self.failed / "report.json", self.previous_story / "32-7.png",
                 *self.endpoint.glob("*.claim")]
        for stage in ("confirm", "audit"):
            for path in paths:
                data = path.read_bytes()
                path.write_bytes(data + b"x")
                with self.subTest(stage=stage, path=path.name), self.assertRaises(ValueError):
                    self.send(**{stage: seal})
                path.write_bytes(data)
            if stage == "confirm":
                self.assertFalse(self.story.exists() or self.trials.exists())
                out = self.send(confirm=seal)
        trial = self.trials / out["trial"]
        for path in [*trial.iterdir(), *(self.story / seal).iterdir()]:
            data = path.read_bytes()
            path.write_bytes(data + b"x")
            with self.subTest(file=path.name), self.assertRaises(ValueError):
                self.send(audit=seal)
            path.write_bytes(data)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        self.play.assert_awaited_once()

    def test_rehashed_frames_and_counts_cannot_replace_trial(self):
        out = self.confirmed()
        seal = out["seal"]
        folder = self.story / seal
        raw = (folder / "report.json").read_bytes()
        for changed in (dict(released=1), dict(boots=1), dict(ended=0), dict(trusted=7), dict(extra=1)):
            report = json.loads(raw)
            report["views"][0]["sample"].update(changed)
            prior.prior.rewrite(folder, report)
            with self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
                self.send(audit=seal)
        path = folder / "32-7.png"
        for replacement in ((folder / "32-6.png").read_bytes(), fixture.picture((32, 24), 135)):
            report = json.loads(raw)
            path.write_bytes(replacement)
            report["views"][0]["frames"][7] = h.sha(replacement)
            prior.prior.rewrite(folder, report)
            with self.assertRaises(ValueError):
                self.send(audit=seal)
        self.assertEqual({p.name for p in self.trials.iterdir()}, {out["trial"]})
        self.play.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
