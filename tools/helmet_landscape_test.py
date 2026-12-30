"""Synthetic history and two-size landscape receipts, without any browser."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density_test as prior  # noqa: E402
import helmet_landscape as app  # noqa: E402
from helmet_room_display_test import frame  # noqa: E402

h = app.h
OLD, NEW = "d"*40, "e"*40
BASE = {"manifest.json", "report.json", "receipt.sha256"}


class History(unittest.TestCase):
    invoke = prior.History.invoke
    enter = prior.History.enter
    density = prior.History.send

    @classmethod
    def setUpClass(cls):
        cls.pictures = tuple(frame(size) for size in app.landscape.VIEWS)

    def setUp(self):
        prior.History.setUp(self)
        self.old = self.density(confirm=self.density()["seal"])
        self.run.reset_mock()
        self.request = dict(self.req, densityRelease=OLD, densitySeal=self.old["seal"])
        self.path = self.hub / "landscapes"
        rows = [dict(width=w, height=y, meshes=1, triangles=1, pixels=2, colors=2,
                     sha256=h.sha(data)) for (w, y), data in zip(
                         app.landscape.VIEWS, self.pictures, strict=True)]
        self.sample = dict(prior.prior.OK, density=prior.GOOD, frames=rows)

        async def observe(*args, ground, **kwargs):
            ground.pictures = self.pictures
            return self.sample
        self.run.side_effect = observe

    def send(self, **extra):
        return self.invoke(app, NEW, dict(self.request, **extra))

    def test_success_and_read_only_audit(self):
        preview = self.send()
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["executed"])
        self.assertFalse(self.path.exists())
        self.run.assert_not_called()
        seal = preview["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "observed")
        self.assertEqual(result["sample"], self.sample)
        self.assertTrue(result["current"] and result["verified"])
        self.assertFalse(result["readOnly"])
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()
        phase = self.run.call_args.kwargs["ground"]
        self.assertIsInstance(phase, app.landscape.Phase)
        self.assertIs(phase.prior, self.extract.return_value)
        files = result["files"]
        self.assertEqual({k for k in files if files[k] != self.old["files"][k]}, {"host"})
        folder = self.path / seal
        self.assertEqual({p.name for p in folder.iterdir()}, BASE | {"1366.png", "1920.png"})
        manifest = dict(project="demo", release=NEW, schema=1, scope="landscape-display",
                        identity="1"*64, source=h.sha(h.canonical(self.req["height"])),
                        densityRelease=OLD, densitySeal=self.old["seal"], heightProof=self.req["proof"],
                        bindings=h.sha(h.canonical(self.req["bindings"])), files=files,
                        observer=phase.observer_digest(), views=((1366, 768), (1920, 1080)))
        self.assertEqual((folder / "manifest.json").read_bytes(), h.canonical(manifest))
        self.assertEqual(seal, h.sha(h.canonical(manifest)))
        claim = h.sha(h.canonical(["demo", NEW, self.req["height"]["host"]["hostSha256"]]))
        self.assertEqual((self.path / (claim + ".claim")).read_text(), seal)
        for name, image in zip(("1366.png", "1920.png"), self.pictures, strict=True):
            self.assertEqual(h.regular(folder / name, 9_000_000), image)
        self.assertNotIn("PRIVATE", (folder / "report.json").read_text())

    def test_history_scope_and_api_drift(self):
        for bad in (self.req, dict(self.req, confirm=self.old["seal"])):
            with self.assertRaisesRegex(ValueError, "LANDSCAPE_HISTORY"):
                app.density._handoff(self.root, "demo", OLD, bad, self.guard, self.bind, rebuild=True)
        with self.assertRaisesRegex(ValueError, "SCOPE"):
            self.invoke(app, NEW, self.req)
        for bad in (dict(extra=True), dict(confirm="1"*64, audit="1"*64),
                    dict(bindings=list(reversed(self.req["bindings"]))),
                    dict(densitySeal="0"*64), dict(densitySeal=False), dict(confirm="0"*64)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        with patch.object(app.landscape, "link", side_effect=lambda s: dict(s, mesh=b"other")):
            with self.assertRaisesRegex(ValueError, "LANDSCAPE_API"):
                self.send()
        (self.hub / "densities" / self.old["seal"] / "receipt.sha256").write_bytes(b"0"*64)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send()
        self.assertFalse(self.path.exists())
        self.run.assert_not_called()

    def test_blocked_density_cannot_supply_scripts(self):
        folder = self.hub / "densities" / self.old["seal"]
        report = json.loads((folder / "report.json").read_bytes())
        del report["sample"]
        report.update(status="blocked", code="DENSITY_RESULT")
        raw = h.canonical(report)
        (folder / "report.json").write_bytes(raw)
        (folder / "receipt.sha256").write_text(h.sha(raw))
        self.assertEqual(self.density(audit=self.old["seal"])["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "TERRAIN_HISTORY"):
            self.send()
        self.assertFalse(self.path.exists())
        self.run.assert_not_called()

    def test_claim_survives_changed_observer(self):
        seal = self.send()["seal"]
        self.send(confirm=seal)
        with patch.object(app.landscape.Phase, "observer_digest", return_value="2"*64):
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                self.send(audit=seal)
            replacement = self.send()["seal"]
            self.assertNotEqual(replacement, seal)
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.send(confirm=replacement)
        self.run.assert_awaited_once()

    def test_tamper(self):
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.path / seal
        for name in ("1366.png", "1920.png", "receipt.sha256", "manifest.json", "report.json"):
            path = folder / name
            data = path.read_bytes()
            path.write_bytes(data + b"x")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.send(audit=seal)
            path.write_bytes(data)
        h.save(folder / "extra", b"x")
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(audit=seal)
        (folder / "extra").unlink()
        path = folder / "report.json"
        data = json.loads(path.read_bytes())
        data["sample"]["frames"][1]["sha256"] = "1"*64
        record = h.canonical(data)
        path.write_bytes(record)
        (folder / "receipt.sha256").write_text(h.sha(record))
        with self.assertRaisesRegex(ValueError, "LANDSCAPE_IMAGE"):
            self.send(audit=seal)
        self.run.assert_awaited_once()

    def blocked(self, code):
        seal = self.send()["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["code"], code)
        self.assertNotIn("sample", result)
        self.assertEqual({f.name for f in (self.path / seal).iterdir()}, BASE)
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()

    def test_bad_second_image_leaves_no_first_image(self):
        self.pictures = (self.pictures[0], self.pictures[0])
        self.blocked("LANDSCAPE_IMAGE")

    def test_bad_sample(self):
        self.sample["frames"][1]["colors"] = 1
        self.blocked("LANDSCAPE_SAMPLE")

    def test_browser_failure_is_anonymous(self):
        self.run.side_effect = RuntimeError("PRIVATE")
        self.blocked("TERRAIN_BROWSER")


if __name__ == "__main__":
    unittest.main()
