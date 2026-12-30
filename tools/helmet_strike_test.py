"""Synthetic edit history, private frame pairs and one-shot terrain input."""

import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_excavate_test as prior  # noqa: E402
import helmet_glb_image_test as png  # noqa: E402
import helmet_strike as app  # noqa: E402

h = app.h
OLD, NEW = "e"*40, "f"*40
BASE = {"manifest.json", "report.json", "receipt.sha256"}


def picture(color):
    width, height = 1366, 768
    side = bytes((21, 34, 51)) * (width//2-8)
    row = b"\0" + side + bytes(color)*16 + side
    border = (b"\0" + bytes((21, 34, 51))*width)*(height//2-8)
    raw = zlib.compress(border + row*16 + border)
    return png.png(width, height, middle=png.chunk(b"IDAT", raw))


class History(unittest.TestCase):
    invoke = prior.History.invoke
    enter = prior.History.enter
    edit = prior.History.send

    @classmethod
    def setUpClass(cls):
        cls.images = (picture([165, 194, 125]), picture([110, 145, 106]))

    def setUp(self):
        prior.History.setUp(self)
        self.old = self.edit(confirm=self.edit()["seal"])
        self.run.reset_mock()
        self.bind.reset_mock()
        self.request = dict(self.req, editRelease=OLD, editSeal=self.old["seal"])
        self.path = self.hub / "terrain-strikes"
        rows = [dict(triangles=2, changed=n) for n in (0, 256)]
        strike = dict(clicks=1, trusted=True, center=True, frames=rows)
        self.sample = dict(prior.SAMPLE, strike=strike, frames=[h.sha(b) for b in self.images])

        async def observe(*args, ground):
            ground.pictures = self.images
            return self.sample

        self.run.side_effect = observe

    def send(self, **extra):
        return self.invoke(app, NEW, dict(self.request, **extra))

    def history(self):
        return {f: f.read_bytes() for f in self.hub.rglob("*")
                if f.is_file() and self.path not in f.parents}

    def test_history_and_read_back(self):
        before = self.history()
        with patch.object(app.excavate, "_handoff", wraps=app.excavate._handoff) as older:
            preview = self.send()
            self.assertEqual(preview["status"], "preview")
            self.assertFalse(preview["executed"] or self.path.exists())
            self.run.assert_not_called()
            seal = preview["seal"]
            result = self.send(confirm=seal)
            self.assertEqual(result["status"], "observed")
            self.assertEqual(result["sample"], self.sample)
            self.assertTrue(result["verified"] and result["current"])
            self.assertFalse(result["readOnly"] or result["submitted"] or result["accepted"])
            self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.send(confirm=seal)
            self.assertEqual(older.call_count, 4)
            for call in older.call_args_list:
                self.assertEqual(call.args[2], OLD)
                self.assertEqual(call.args[3], dict(self.req, audit=self.old["seal"]))
                self.assertEqual(call.kwargs, dict(rebuild=True))
        self.assertEqual(self.history(), before)
        self.assertEqual(sum(call.args[1] for call in self.bind.call_args_list), 1)
        self.run.assert_awaited_once()
        phase = self.run.call_args.kwargs["ground"]
        self.assertIsInstance(phase, app.strike.Phase)
        scripts, files, roles, point, observer = self.run.call_args.args
        self.assertEqual(files, h.fingerprint(scripts))
        self.assertEqual(files, result["files"])
        self.assertEqual({k for k in files if files[k] != self.old["files"][k]}, {"host"})
        self.assertEqual(scripts["host"].count(b"__maoeViewApi"), 1)
        self.assertEqual((roles, point), (prior.support.fixture.ROLES, "0"*48))
        self.assertEqual(observer, phase.observer_digest())
        folder = self.path / seal
        manifest = dict(schema=1, project="demo", scope="terrain-strike", release=NEW,
                        identity="1"*64, source=h.sha(h.canonical(self.req["height"])),
                        editRelease=OLD, editSeal=self.old["seal"], heightProof=self.req["proof"],
                        bindings=h.sha(h.canonical(self.req["bindings"])), files=files,
                        observer=observer, view=[1366, 768])
        self.assertEqual(h.regular(folder / "manifest.json", 4096), h.canonical(manifest))
        self.assertEqual(seal, h.sha(h.canonical(manifest)))
        claim = h.sha(h.canonical(["demo", NEW, self.req["height"]["host"]["hostSha256"]]))
        self.assertEqual(h.regular(self.path / (claim + ".claim"), 64), seal.encode())
        self.assertEqual({p.name for p in folder.iterdir()}, BASE | {"before.png", "after.png"})
        for name, image in zip(("before.png", "after.png"), self.images, strict=True):
            self.assertEqual(h.regular(folder / name, 9_000_000), image)
        for name in BASE:
            self.assertNotIn(b"PRIVATE", (folder / name).read_bytes())

    def test_scope_and_source(self):
        for req in (self.req, dict(self.req, confirm=self.old["seal"])):
            with self.assertRaises(ValueError):
                app.excavate._handoff(self.root, "demo", OLD, req, self.guard,
                                      self.bind, rebuild=True)
        for bad in (dict(x=0), dict(confirm="a"*64, audit="b"*64), dict(editSeal=False),
                    dict(editSeal="1"*64), dict(editRelease="a"*40), dict(confirm="b"*64),
                    dict(height=dict(self.req["height"], caller="other")),
                    dict(bindings=list(reversed(self.req["bindings"])))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        for changes in ({}, dict(host=b"new", mesh=b"other"), dict(host=b"new", extra=b"other")):
            with patch.object(app.landscape, "link", side_effect=lambda s: dict(s, **changes)):
                with self.assertRaisesRegex(ValueError, "STRIKE_API"):
                    self.send()
        (self.hub / "terrain-edits" / self.old["seal"] / "receipt.sha256").write_bytes(b"0"*64)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send()
        self.assertFalse(self.path.exists())
        self.run.assert_not_called()

    def test_blocked_history_never_rebuilt(self):
        folder = self.hub / "terrain-edits" / self.old["seal"]
        report = json.loads((folder / "report.json").read_bytes())
        del report["sample"]
        report.update(status="blocked", code="EDIT_GEOMETRY")
        raw = h.canonical(report)
        (folder / "report.json").write_bytes(raw)
        (folder / "receipt.sha256").write_text(h.sha(raw))
        self.assertEqual(self.edit(audit=self.old["seal"])["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "TERRAIN_HISTORY"):
            self.send()
        self.assertFalse(self.path.exists())
        self.run.assert_not_called()

    def test_claim_is_not_reset_by_new_observer(self):
        seal = self.send()["seal"]
        self.send(confirm=seal)
        with patch.object(app.strike.Phase, "observer_digest", return_value="2"*64):
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                self.send(audit=seal)
            replacement = self.send()["seal"]
            self.assertNotEqual(seal, replacement)
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.send(confirm=replacement)
        self.run.assert_awaited_once()

    def test_binding_change_during_capture_preserves_claim(self):
        seal = self.send()["seal"]
        original = self.bind.return_value
        observe = self.run.side_effect

        async def change(*args, ground):
            result = await observe(*args, ground=ground)
            self.bind.return_value = dict(original, binding="2"*64)
            return result

        self.run.side_effect = change
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(confirm=seal)
        self.assertEqual({p.name for p in (self.path / seal).iterdir()}, {"manifest.json"})
        self.assertEqual(len(list(self.path.glob("*.claim"))), 1)
        self.bind.return_value = original
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()

    def test_image_and_receipt_tamper(self):
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.path / seal
        for name in BASE | {"before.png", "after.png"}:
            file = folder / name
            original = file.read_bytes()
            file.write_bytes(original+b"x")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.send(audit=seal)
            file.write_bytes(original)
        h.save(folder / "extra", b"x")
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(audit=seal)
        (folder / "extra").unlink()
        report = json.loads((folder / "report.json").read_bytes())
        replacement = picture([166, 194, 125])
        (folder / "after.png").write_bytes(replacement)
        report["sample"]["frames"][1] = h.sha(replacement)
        raw = h.canonical(report)
        (folder / "report.json").write_bytes(raw)
        (folder / "receipt.sha256").write_text(h.sha(raw))
        with self.assertRaisesRegex(ValueError, "STRIKE_PIXELS"):
            self.send(audit=seal)
        self.run.assert_awaited_once()

    def blocked(self):
        seal = self.send()["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("sample", result)
        self.assertEqual({p.name for p in (self.path / seal).iterdir()}, BASE)
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()
        return result["code"]

    def test_failed_pair_leaves_no_first_image(self):
        self.images = self.images[:1] * 2
        self.assertEqual(self.blocked(), "STRIKE_IMAGE")

    def test_untrusted_input(self):
        self.sample["strike"]["trusted"] = False
        self.assertEqual(self.blocked(), "STRIKE_RECEIPT")

    def test_failure_is_anonymous(self):
        self.run.side_effect = RuntimeError("PRIVATE")
        self.assertEqual(self.blocked(), "TERRAIN_BROWSER")

    def test_cli(self):
        def session(key, release, request, handler):
            return handler(self.root, key, release, request, self.guard, self.bind)

        def dispatch(raw, expected):
            with patch.object(sys, "argv", ["strike", "demo", "--release", NEW]), \
                    patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw))), \
                    patch.object(sys, "stdout", io.StringIO()) as output, \
                    patch.object(app.terrain.world, "_session", side_effect=session):
                self.assertEqual(app.main(), expected)
                return json.loads(output.getvalue())

        preview = dispatch(h.canonical(self.request), 0)
        self.assertEqual(preview, self.send())
        self.assertEqual(dispatch(b'{"editSeal":1,"editSeal":2}', 2)["status"], "blocked")
        self.assertEqual(dispatch(b" "*(app.LIMIT+1), 2)["code"], "LIMIT")
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
