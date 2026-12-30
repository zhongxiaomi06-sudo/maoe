"""Private relief evidence on synthetic masks and the pinned synthetic ridge."""

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb_image_test as png  # noqa: E402
import helmet_landscape_test as prior  # noqa: E402
import helmet_relief as app  # noqa: E402
import helmet_relief_probe_test as fixture  # noqa: E402

h = app.h
NEW = "f"*40
BG = b"\x08\x1e\x30"
WHITE = b"\xff\xff\xff"
EDGE = b"\x08\x1e\x31"
TINT = b"\xc0\x80\x40"


def image(size, left, right, *, x=1, bg=BG):
    w, height = size
    stride = len(bg)
    data = bytearray((b"\0"+bg*w)*height)
    for y in range(1, 11):
        offset = y*(w*stride+1)+1+x*stride
        data[offset:offset+10*stride] = left*6 + right*4
    return png.png(w, height, color=6 if stride == 4 else 2,
                   middle=png.chunk(b"IDAT", zlib.compress(data, 1)))


class Metrics(unittest.TestCase):
    size = (20, 20)

    def setUp(self):
        self.data = image(self.size, EDGE, TINT)
        self.row = dict(sha256=h.sha(self.data), pixels=100, colors=3)

    def test_weak_edge_and_true_foreground_only(self):
        bg, mask, row = app._pixels(self.data, self.size, self.row)
        self.assertEqual(bg, tuple(BG))
        self.assertEqual(mask.count(1), 100)
        self.assertEqual(mask[21], 1)
        self.assertEqual(mask[20], 0)
        self.assertEqual(row["coveragePpm"], 250000)
        self.assertEqual(row["dominantPpm"], 600000)
        self.assertEqual(row["spread"], 184)
        self.assertEqual(row["mask"], h.sha(mask))

    def test_false_counts_or_translucent_pixels(self):
        for changes, reason in [(dict(colors=2), "COLORS"), (dict(pixels=99), "COVERAGE"),
                                (dict(sha256="1"*64), "IMAGE")]:
            with self.assertRaisesRegex(ValueError, "RELIEF_"+reason):
                app._pixels(self.data, self.size, dict(self.row, **changes))
        alpha = image(self.size, EDGE+b"\xfe", TINT+b"\xff", bg=BG+b"\xff")
        with self.assertRaisesRegex(ValueError, "RELIEF_ALPHA"):
            app._pixels(alpha, self.size, dict(self.row, sha256=h.sha(alpha)))

    def test_palette_cap_and_histogram(self):
        size = (100, 100)
        data = bytearray((b"\0"+BG*100)*100)
        for i in range(5000):
            pos = (1+i//98)*301+4+(i % 98)*3
            data[pos:pos+3] = i.to_bytes(3, "big")
        blob = png.png(*size, middle=png.chunk(b"IDAT", zlib.compress(data)))
        row = dict(sha256=h.sha(blob), pixels=5000, colors=4096)
        _, _, metrics = app._pixels(blob, size, row)
        self.assertEqual(metrics["colors"], 4096)
        self.assertEqual(metrics["dominantPpm"], 200)


class History(unittest.TestCase):
    invoke = prior.History.invoke
    enter = prior.History.enter
    density = prior.History.density
    landscape = prior.History.send

    @classmethod
    def setUpClass(cls):
        cls.pictures = tuple(image(size, WHITE, WHITE) for size in app.relief.VIEWS)
        cls.new = tuple(image(size, EDGE, TINT) for size in app.relief.VIEWS)

    def setUp(self):
        prior.History.setUp(self)
        self.frames = self.sample["frames"]
        for row in self.frames:
            row["pixels"] = 100
        self.dest = self.hub / "reliefs"

    def prepare(self):
        self.old = self.landscape(confirm=self.landscape()["seal"])
        self.payload = dict(self.request, landscapeRelease=prior.NEW, landscapeSeal=self.old["seal"])
        self.former = self.path / self.old["seal"]
        self.pictures = self.new
        self.frames = [dict(row, colors=3, sha256=h.sha(blob))
                       for row, blob in zip(self.frames, self.new, strict=True)]
        self.sample = dict(self.sample, frames=self.frames)
        self.run.reset_mock()
        self.bind.reset_mock()

    def send(self, **extra):
        return self.invoke(app, NEW, dict(self.payload, **extra))

    def test_separate_observer_and_audit(self):
        self.prepare()
        preview = self.send()
        self.run.assert_not_awaited()
        self.assertFalse(self.dest.exists())
        self.assertEqual(preview["files"], self.old["files"])
        seal = preview["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "observed")
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        self.run.assert_awaited_once()
        phase = self.run.call_args.kwargs["ground"]
        self.assertIs(type(phase), app.relief.Phase)
        old = json.loads((self.former / "manifest.json").read_bytes())
        info = dict(old, release=NEW, scope="relief-display", observer=phase.observer_digest(),
                    landscapeRelease=prior.NEW, landscapeSeal=self.old["seal"])
        self.assertNotEqual(info["observer"], old["observer"])
        self.assertEqual(h.sha(h.canonical(info)), seal)
        folder = self.dest / seal
        self.assertEqual({p.name for p in folder.iterdir()}, prior.BASE | {"1366.png", "1920.png"})
        self.assertEqual((folder / "manifest.json").read_bytes(), h.canonical(info))
        for i, item in enumerate(result["comparison"]):
            self.assertEqual(item["dominantPpm"], 600000)
            self.assertEqual(item["pixels"], 100)
            self.assertEqual((folder / app.display._NAMES[i]).read_bytes(), self.new[i])
        claim = h.sha(h.canonical(["demo", NEW, self.req["height"]["host"]["hostSha256"]]))
        self.assertEqual((self.dest / (claim+".claim")).read_text(), seal)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)

    def test_history_and_replay_drift(self):
        self.prepare()
        seal = self.send()["seal"]
        for bad in (dict(extra=1), dict(landscapeSeal="a"*64), dict(densitySeal="b"*64),
                    dict(landscapeRelease="a"*40), dict(confirm=seal, audit=seal)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        path = self.former / "1366.png"
        path.write_bytes(self.new[0])
        with self.assertRaises(ValueError):
            self.send(confirm=seal)
        self.assertFalse(self.dest.exists())
        self.run.assert_not_awaited()

    def test_denied_previous_observation(self):
        self.run.side_effect = ValueError("LANDSCAPE_RENDER")
        self.prepare()
        self.assertEqual(self.old["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "RELIEF_HISTORY"):
            self.send()
        self.run.assert_not_awaited()

    def blocked(self, code):
        seal = self.send()["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["code"], code)
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        self.assertEqual({p.name for p in (self.dest / seal).iterdir()}, prior.BASE)
        self.run.assert_awaited_once()

    def alter(self, a=EDGE, b=TINT, colors=3, **kwargs):
        self.prepare()
        changed = image(app.relief.VIEWS[1], a, b, **kwargs)
        self.pictures = self.new[0], changed
        self.frames[1].update(sha256=h.sha(changed), colors=colors)

    def test_same_coverage_shifted_mask(self):
        self.alter(x=2)
        self.blocked("RELIEF_MASK")

    def test_background_drift(self):
        self.alter(bg=b"\x08\x1e\x2f")
        self.blocked("RELIEF_BACKGROUND")

    def test_low_contrast(self):
        self.alter(EDGE, b"\x08\x1e\x40")
        self.blocked("RELIEF_CONTRAST")

    def test_forged_metrics_and_changed_image(self):
        self.prepare()
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.dest / seal
        path = folder / "1920.png"
        path.write_bytes(self.new[0])
        with self.assertRaises(ValueError):
            self.send(audit=seal)
        path.write_bytes(self.new[1])
        report = folder / "report.json"
        obj = json.loads(report.read_bytes())
        obj["comparison"][1]["dominantPpm"] = 7
        data = h.canonical(obj)
        report.write_bytes(data)
        (folder / "receipt.sha256").write_text(h.sha(data))
        with self.assertRaisesRegex(ValueError, "RELIEF_CHANGED"):
            self.send(audit=seal)
        self.run.assert_awaited_once()


@unittest.skipUnless(fixture.old.d.prior.fixture.LIB, "requires the pinned library")
class Browser(unittest.TestCase):
    def test_ridge_after_original(self):
        assets = fixture.fixture("ridge")
        scripts, roles, point = assets
        old = fixture.old.phase()
        prior_sample = asyncio.run(app.terrain.probe.run(
            scripts, h.fingerprint(scripts), roles, point, old.observer_digest(), ground=old))
        reference = []
        for size, row, data in zip(app.relief.VIEWS, prior_sample["frames"], old.pictures, strict=True):
            bg, bits, _ = app._pixels(data, size, row)
            reference.append((row, bg, bits))
        phase = fixture.phase()
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        raw = h.canonical(dict(observer=phase.observer_digest(), files=h.fingerprint(scripts)))
        summary = dict(seal=h.sha(raw), files=h.fingerprint(scripts), scope="relief-display")
        h.save(root / "manifest.json", raw)
        app._record(root, summary, assets, phase.observer_digest(), phase, reference, lambda: None)
        result = app._audit(root, summary, raw, phase, reference)
        self.assertEqual(result["status"], "observed", result)
        self.assertEqual(len(result["comparison"]), 2)
        for row in result["comparison"]:
            self.assertEqual(row["colors"], 3)
            self.assertGreater(row["spread"], 64)
            self.assertEqual(row["mask"], h.sha(reference[0 if row["width"] == 1366 else 1][2]))


if __name__ == "__main__":
    unittest.main()
