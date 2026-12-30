"""Synthetic room, pointer plan and screenshot receipts. No live browser."""

import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_controls as app  # noqa: E402
import helmet_room_alpha_test as alpha  # noqa: E402
import helmet_room_display_test as fixture  # noqa: E402
import helmet_room_mouse_test as exercise  # noqa: E402

h, view = app.h, app.view
OLD, NEW = "d"*40, "e"*40
COUNTS = dict(trusted=4, picks=4, highlights=3, restores=3, moves=1, arrivals=1, intermediate=1)
BASE = {"manifest.json", "report.json", "receipt.sha256"}


class Evidence(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.base = self.home / "helmet"
        self.base.mkdir(mode=0o700)
        self.path = self.base / "room-controls"
        self.pin = self.base / "original-scope.sha256"
        h.save(self.pin, b"a"*64)
        self.guard = Mock()
        self.bind = Mock(return_value=dict(binding="c"*64, patches=[]))
        self.history = self.enterContext(patch.object(app.terrain.trial, "_history"))
        self.enterContext(patch.object(view, "VIEWS", fixture.SIZES))
        entries = {view._BASE + "scene.js": ("script", "text/javascript", b"synthetic")}
        self.assets = entries, ["./placeholder"], b"observer"
        self.assemble = self.enterContext(patch.object(view, "assemble", return_value=self.assets))
        self.program = self.enterContext(patch.object(app.mouse, "program", return_value=b"input"))
        self.images = [fixture.frame(s) for s in view.VIEWS]
        self.display = self.enterContext(patch.object(view, "run", AsyncMock(
            return_value=[(fixture.SAMPLE, data) for data in self.images])))
        self.results = [(dict(draw=fixture.SAMPLE, input=COUNTS), (data,)*5) for data in self.images]
        self.mouse = self.enterContext(patch.object(app.mouse, "run", AsyncMock(return_value=self.results)))
        self.old = dict.fromkeys(app.display.FIELDS, "private-value")
        self.old["scopeProof"] = "a"*64
        self.ids = ["sampleA", "sampleB", "sampleC"]
        self.points = [[[1, 2], [3, 4], [5, 6], [7, 8]], [[9, 10], [11, 12], [13, 14], [15, 16]]]

    def prepare(self):
        def send(**extra):
            return app.display.handoff(self.home, "demo", OLD, dict(self.old, **extra),
                                       self.guard, self.bind)
        self.seal = send()["seal"]
        self.prior = send(confirm=self.seal)
        self.previous = self.base / "rooms" / self.seal
        self.req = dict(self.old, ids=self.ids, points=self.points, roomRelease=OLD, roomSeal=self.seal)
        self.assemble.reset_mock()
        self.bind.reset_mock()

    def send(self, **extra):
        return app.handoff(self.home, "demo", NEW, dict(self.req, **extra), self.guard, self.bind)

    def test_preview_success_and_exact_replay(self):
        self.prepare()
        preview = self.send()
        self.assemble.assert_called_once_with(self.old, b"a"*64)
        self.program.assert_called_once_with(self.assets[2])
        self.history.assert_called_once_with(OLD, NEW)
        self.assertFalse(self.path.exists())
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["executed"])
        self.mouse.assert_not_awaited()
        files = dict(self.prior["files"], observer=h.sha(b"input"))
        info = dict(project="demo", release=NEW, identity="c"*64, original="a"*64,
                    scope="room-controls", schema=1, files=files, views=view.VIEWS,
                    roomRelease=OLD, roomSeal=self.seal, source=h.sha(h.canonical(self.old)),
                    ids=h.sha(h.canonical(self.ids)), points=h.sha(h.canonical(self.points)))
        raw = h.canonical(info)
        seal = h.sha(raw)
        self.assertEqual(preview["seal"], seal)
        self.assertEqual(preview["files"], files)
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "observed")
        self.assertTrue(result["current"] and result["verified"])
        self.assertFalse(result["readOnly"] or result["accepted"] or result["submitted"])
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        self.assertEqual(self.assemble.call_count, 3)
        claim = h.sha(h.canonical(["demo", NEW, "a"*64])) + ".claim"
        self.assertEqual((self.path / claim).read_text(), seal)
        folder = self.path / seal
        self.assertEqual((folder / "manifest.json").read_bytes(), raw)
        names = BASE | {f"{n}-{i}.png" for n in (32, 48) for i in range(5)}
        self.assertEqual({p.name for p in folder.iterdir()}, names)
        for size, row, data in zip(view.VIEWS, result["views"], self.images, strict=True):
            self.assertEqual(row["frames"], [h.sha(data)]*5)
            self.assertEqual(row["sample"]["input"], COUNTS)
            for i in range(5):
                self.assertEqual(h.regular(folder / f"{size[0]}-{i}.png", 1000), data)
        for path in folder.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.stat().st_nlink, 1)
            for marker in (b"private-value", b"sampleA", h.canonical(self.points)):
                self.assertNotIn(marker, path.read_bytes())
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.display.assert_awaited_once()
        self.mouse.assert_awaited_once_with(*self.assets[:2], b"input", self.ids, self.points)

    def test_bad_plan_and_drift(self):
        self.prepare()
        seal = self.send()["seal"]
        for bad in (dict(ids=["x"]*3), dict(ids=["a", "b", "constructor"]), dict(points=[]),
                    dict(points=[self.points[0], [[True, 10], *self.points[1][1:]]]),
                    dict(unknown=1), dict(audit=seal, confirm=seal), dict(roomSeal="1"*64),
                    dict(confirm=seal, ids=self.ids[::-1]), dict(confirm=seal, points=self.points[::-1]),
                    dict(confirm=seal, decoder="different"), dict(scopeProof="b"*64)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        self.program.return_value = self.assets[2]
        with self.assertRaisesRegex(ValueError, "ROOM_PROGRAM"):
            self.send()
        self.assertFalse(self.path.exists())
        self.mouse.assert_not_awaited()

    def test_previous_receipt_must_be_complete_and_successful(self):
        self.display.return_value[0] = ("ROOM_LOAD", None)
        self.prepare()
        self.assertEqual(self.prior["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
            self.send()
        self.program.assert_not_called()
        self.mouse.assert_not_awaited()
        self.assertFalse(self.path.exists())

    def test_tampered_old_files_block_observation(self):
        self.prepare()
        seal = self.send()["seal"]
        old_claim, = self.previous.parent.glob("*.claim")
        for path in [old_claim, *self.previous.iterdir()]:
            data = path.read_bytes()
            path.write_bytes(data + b"x")
            with self.subTest(leaf=path.name), self.assertRaises(ValueError):
                self.send(confirm=seal)
            path.write_bytes(data)
        self.assertFalse(self.path.exists())
        self.mouse.assert_not_awaited()

    def test_independent_claim_blocks_a_different_plan(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        other = self.send(ids=self.ids[::-1])["seal"]
        self.assertNotEqual(other, seal)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(ids=self.ids[::-1], confirm=other)
        self.mouse.assert_awaited_once()

    def test_partial_failure_keeps_only_complete_view(self):
        self.prepare()
        self.results[0] = ("ROOM_CONTROL_MOVE", None)
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual(out["views"][0]["code"], "ROOM_CONTROL_MOVE")
        self.assertEqual(len(out["views"][1]["frames"]), 5)
        self.assertEqual({p.name for p in (self.path / seal).iterdir()},
                         BASE | {f"48-{i}.png" for i in range(5)})
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_invalid_stats_or_late_image_leave_no_partial_files(self):
        self.prepare()
        self.results[0] = (dict(draw=fixture.SAMPLE, input=dict(COUNTS, arrivals=True)),
                           self.results[0][1])
        self.results[1] = (self.results[1][0], (*self.results[1][1][:-1], b"bad"))
        seal = self.send()["seal"]
        out = self.send(confirm=seal)
        self.assertEqual([v["code"] for v in out["views"]], ["ROOM_COUNTS", "ROOM_PNG"])
        self.assertEqual({p.name for p in (self.path / seal).iterdir()}, BASE)
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))

    def test_validate_draw_and_actions(self):
        sample, pictures = self.results[0]
        unloaded = dict(fixture.SAMPLE, alphaMaterials=0, alphaLoads=0, alphaDraws=0)
        for changed in (dict(draw=unloaded), dict(draw=dict(fixture.SAMPLE, triangles=0)),
                        dict(input=dict(COUNTS, extra=1)), dict(input=dict(COUNTS, moves=0)),
                        dict(extra=True)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                app._row(view.VIEWS[0], dict(sample, **changed), pictures)
        for invalid in (pictures[:-1], list(pictures), pictures + pictures):
            with self.assertRaisesRegex(ValueError, "ROOM_PNG"):
                app._row(view.VIEWS[0], sample, invalid)

    def test_tampered_frames_and_rehashed_statistics(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.path / seal
        path = folder / "32-4.png"
        os.link(path, self.home / "alias")
        with self.assertRaisesRegex(ValueError, "PRIVATE_FILE"):
            self.send(audit=seal)
        (self.home / "alias").unlink()
        for path in folder.iterdir():
            data = path.read_bytes()
            path.write_bytes(data + b"x")
            with self.subTest(name=path.name), self.assertRaises(ValueError):
                self.send(audit=seal)
            path.write_bytes(data)
        report = folder / "report.json"
        obj = json.loads(report.read_bytes())
        obj["views"][0]["sample"]["input"]["highlights"] = 2
        record = h.canonical(obj)
        report.write_bytes(record)
        (folder / "receipt.sha256").write_text(h.sha(record))
        with self.assertRaisesRegex(ValueError, "ROOM_COUNTS"):
            self.send(audit=seal)
        self.mouse.assert_awaited_once()


def interactive_room():
    # The mouse fixture by itself has no translucent panel. Bind the original
    # synthetic swatch to a separate box, away from the three pick targets.
    body = exercise.module(("const plane=", """
      const map=await new scope.TextureLoader().loadAsync(paths[1])
      const panel=new scope.Mesh(new scope.BoxGeometry(1,.8,.04),
                                 new scope.MeshStandardMaterial({map}))
      panel.position.set(2,-1,0)
      scene.add(panel)
      const plane="""))
    entries, paths, program = exercise.fixture.inputs(body)
    blob = base64.b64decode(alpha._SWATCHES[1], validate=True)
    old, paths[1] = paths[1], "./r/" + h.sha(blob) + ".webp"
    entries.pop(view._BASE + old[2:])
    entries[view._BASE + paths[1][2:]] = ("image", "image/webp", blob)
    key = view._BASE + "scene.js"
    kind, mime, linked = entries[key]
    assert linked.count(old.encode()) == 1
    entries[key] = kind, mime, linked.replace(old.encode(), paths[1].encode())
    return entries, paths, program


class Browser(unittest.TestCase):
    def test_display_to_mouse_to_read_only_audit(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        base = home / "helmet"
        base.mkdir(mode=0o700)
        h.save(base / "original-scope.sha256", b"a"*64)
        guard = Mock()
        bind = Mock(return_value=dict(binding="c"*64, patches=[]))
        self.enterContext(patch.object(app.terrain.trial, "_history"))
        self.enterContext(patch.object(view, "VIEWS", exercise.fixture._SIZES))
        self.enterContext(patch.object(view, "assemble", return_value=interactive_room()))
        old = dict.fromkeys(app.display.FIELDS, "fixture")
        old["scopeProof"] = "a"*64

        def send(target, release, payload, **extra):
            return target.handoff(home, "demo", release, dict(payload, **extra), guard, bind)

        prior = send(app.display, OLD, old)
        shown = send(app.display, OLD, old, confirm=prior["seal"])
        self.assertEqual(shown["status"], "observed", shown["views"])
        now = dict(old, roomRelease=OLD, roomSeal=prior["seal"],
                   ids=exercise._IDS, points=exercise._POINTS)
        preview = send(app, NEW, now)
        result = send(app, NEW, now, confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", result["views"])
        self.assertEqual(send(app, NEW, now, audit=preview["seal"]), dict(result, readOnly=True))
        for size, row in zip(view.VIEWS, result["views"], strict=True):
            self.assertEqual(row["sample"]["draw"]["alphaMaterials"], 1)
            self.assertEqual(row["sample"]["input"], COUNTS)
            self.assertEqual(len(set(row["frames"])), 5)
            for i, digest in enumerate(row["frames"]):
                image = base / "room-controls" / preview["seal"] / f"{size[0]}-{i}.png"
                self.assertEqual(view.frame(h.regular(image, 9_000_000), size), digest)


if __name__ == "__main__":
    unittest.main()
