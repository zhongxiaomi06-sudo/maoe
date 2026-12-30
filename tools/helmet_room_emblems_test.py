"""Synthetic two-stage room history, emblem frame exclusions and audit replay."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, call, patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb_image_test as image  # noqa: E402
import helmet_room_controls_test as prior  # noqa: E402
import helmet_room_emblems as app  # noqa: E402

h, view = app.h, prior.view
NEW = "f"*40


def picture(size, color):
    width, height = size
    row = b"\0" + bytes([color, 2, 10])*width
    return image.png(width, height, middle=image.chunk(b"IDAT", zlib.compress(row*height)))


class Evidence(unittest.TestCase):
    def setUp(self):
        prior.Evidence.setUp(self)
        prior.Evidence.prepare(self)
        self.directory = self.base / "room-emblems"
        self.badge = self.enterContext(patch.object(app.badges, "program", return_value=b"badges"))
        self.frames = [(sample, tuple(picture(size, i) for i in range(5)))
                       for size, (sample, _) in zip(view.VIEWS, self.results, strict=True)]
        self.run = self.enterContext(patch.object(app.badges, "run", AsyncMock(return_value=self.frames)))

    def prepare(self):
        preview = prior.Evidence.send(self)
        self.controls = prior.Evidence.send(self, confirm=preview["seal"])
        self.folder = self.path / preview["seal"]
        self.payload = dict(self.req, controlsRelease=prior.NEW, controlsSeal=preview["seal"])
        self.history.reset_mock()
        self.bind.reset_mock()
        self.assemble.reset_mock()
        self.program.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.payload, **extra), self.guard, self.bind)

    def test_reuses_only_audited_inputs(self):
        self.prepare()
        preview = self.send()
        self.assertEqual(self.history.call_args_list, [call(prior.NEW, NEW), call(prior.OLD, prior.NEW)])
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.program.assert_called_once_with(self.assets[2])
        self.badge.assert_called_once_with(b"input")
        self.assertFalse(self.directory.exists())
        self.run.assert_not_awaited()
        old = json.loads((self.folder / "manifest.json").read_bytes())
        files = dict(old["files"], observer=h.sha(b"badges"))
        info = dict(old, release=NEW, scope="room-emblems", files=files,
                    controlsRelease=prior.NEW, controlsSeal=self.controls["seal"])
        raw = h.canonical(info)
        seal = h.sha(raw)
        self.assertEqual(preview["seal"], seal)
        self.assertEqual(preview["files"], files)
        self.assertFalse(preview["executed"])
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "observed")
        self.assertFalse(result["readOnly"] or result["accepted"] or result["submitted"])
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        self.assertEqual(self.assemble.call_count, 3)
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        self.run.assert_awaited_once_with(*self.assets[:2], b"badges", self.ids, self.points)
        self.display.assert_awaited_once()
        self.mouse.assert_awaited_once()
        self.assertEqual(prior.Evidence.send(self, audit=self.controls["seal"]),
                         dict(self.controls, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        folder = self.directory / seal
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.directory / claim).read_text(), seal)
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        names = prior.BASE | {f"{n}-{i}.png" for n in (32, 48) for i in range(5)}
        self.assertEqual({p.name for p in folder.iterdir()}, names)
        for path in folder.iterdir():
            self.assertEqual(path.stat().st_nlink, 1)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            for marker in (b"private-value", b"sampleA", h.canonical(self.points)):
                self.assertNotIn(marker, path.read_bytes())

    def test_refuses_changed_chain_or_plan(self):
        self.prepare()
        for bad in (dict(roomSeal="1"*64), dict(controlsSeal="2"*64),
                    dict(controlsRelease="3"*40), dict(ids=self.ids[::-1]),
                    dict(points=self.points[::-1]), dict(unknown=True),
                    dict(confirm="1"*64, audit="1"*64)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        self.badge.assert_not_called()
        self.badge.return_value = b"input"
        with self.assertRaisesRegex(ValueError, "ROOM_PROGRAM"):
            self.send()
        self.assertFalse(self.directory.exists())
        self.run.assert_not_awaited()

    def test_rejects_old_blocked_receipt(self):
        self.results[0] = ("ROOM_CONTROL_MOVE", None)
        self.prepare()
        self.assertEqual(self.controls["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.badge.assert_not_called()
        self.run.assert_not_awaited()

    def test_rechecks_both_histories_during_confirmation_and_audit(self):
        self.prepare()
        seal = self.send()["seal"]
        for old in (self.previous, self.folder):
            claim, = old.parent.glob("*.claim")
            for path in [claim, *old.iterdir()]:
                data = path.read_bytes()
                path.write_bytes(data + b"x")
                with self.subTest(path=path.name), self.assertRaises(ValueError):
                    self.send(confirm=seal)
                path.write_bytes(data)
        self.run.assert_not_awaited()
        self.send(confirm=seal)
        for path in (self.previous / "32.png", self.folder / "48-3.png"):
            data = path.read_bytes()
            path.write_bytes(data + b"x")
            with self.assertRaises(ValueError):
                self.send(audit=seal)
            path.write_bytes(data)
        self.run.assert_awaited_once()

    def test_reject_duplicate_and_prior_frame_before_first_write(self):
        self.prepare()
        for i, reused in enumerate((self.frames[0][1][0], self.images[1])):
            sample, pics = self.frames[i]
            self.frames[i] = sample, (*pics[:-1], reused)
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual([v["code"] for v in out["views"]], ["ROOM_EMBLEM_FRAMES"]*2)
        self.assertEqual({p.name for p in (self.directory / seal).iterdir()}, prior.BASE)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_failure_keeps_only_successful_view(self):
        self.prepare()
        self.frames[0] = ("ROOM_EMBLEM_DRAW", None)
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["views"][0]["code"], "ROOM_EMBLEM_DRAW")
        self.assertEqual(len(set(out["views"][1]["frames"])), 5)
        self.assertEqual({p.name for p in (self.directory / seal).iterdir()},
                         prior.BASE | {f"48-{i}.png" for i in range(5)})
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_rehash_does_not_hide_reuse(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.directory / seal
        path = folder / "report.json"
        data = json.loads(path.read_bytes())
        for image_data in (self.images[1], self.frames[1][1][1]):
            (folder / "48-4.png").write_bytes(image_data)
            data["views"][1]["frames"][4] = h.sha(image_data)
            raw = h.canonical(data)
            path.write_bytes(raw)
            (folder / "receipt.sha256").write_text(h.sha(raw))
            with self.assertRaisesRegex(ValueError, "ROOM_EMBLEM_FRAMES"):
                self.send(audit=seal)
        self.run.assert_awaited_once()


class Browser(unittest.TestCase):
    def test_display_mouse_emblems_in_sequence(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        base = home / "helmet"
        base.mkdir(mode=0o700)
        h.save(base / "original-scope.sha256", b"a"*64)
        bind = Mock(return_value=dict(binding="c"*64, patches=[]))
        self.enterContext(patch.object(app.terrain.trial, "_history"))
        self.enterContext(patch.object(view, "VIEWS", prior.exercise.fixture._SIZES))
        # Install the same synthetic per-mesh identity for all three stages.
        entries, paths, program = prior.interactive_room()
        key = view._BASE + "scene.js"
        kind, mime, body = entries[key]
        marker = b"scene.add(object)"
        self.assertEqual(body.count(marker), 1)
        entries[key] = kind, mime, body.replace(marker, b"object.userData.badgeKey=key;" + marker)
        self.enterContext(patch.object(view, "assemble", return_value=(entries, paths, program)))

        def observe(target, release, payload):
            def send(**extra):
                return target.handoff(home, "demo", release, dict(payload, **extra), Mock(), bind)
            seal = send()["seal"]
            report = send(confirm=seal)
            self.assertEqual(report["status"], "observed", report["views"])
            self.assertEqual(send(audit=seal), dict(report, readOnly=True))
            return report

        basic = dict.fromkeys(app.controls.display.FIELDS, "fixture")
        basic["scopeProof"] = "a"*64
        shown = observe(app.controls.display, prior.OLD, basic)
        inputs = dict(basic, roomRelease=prior.OLD, roomSeal=shown["seal"],
                      ids=prior.exercise._IDS, points=prior.exercise._POINTS)
        active = observe(app.controls, prior.NEW, inputs)
        request = dict(inputs, controlsRelease=prior.NEW, controlsSeal=active["seal"])
        result = observe(app, NEW, request)
        for old, row in zip(active["views"], result["views"], strict=True):
            self.assertEqual(row["sample"]["draw"]["alphaMaterials"], 1)
            self.assertEqual(row["sample"]["input"], prior.COUNTS)
            self.assertEqual(len(set(row["frames"])), 5)
            self.assertTrue(set(row["frames"]).isdisjoint(old["frames"]))


if __name__ == "__main__":
    unittest.main()
