"""Exercise the private room receipts with synthetic observations only."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb_image_test as fixture  # noqa: E402
import helmet_room_display as app  # noqa: E402

h, view = app.h, app.view
SAMPLE = dict(first=1, settledAt=2, modelLoads=2, modelLoaded=2, modelUnique=2, modelErrors=0,
              textureLoads=10, textureLoaded=10, textureUnique=8, textureErrors=0, renders=5,
              triangles=22, pixels=300, colors=46, sampledAt=4, modelsInScene=2, modelsDrawn=1,
              loadedMask=3, drawnMask=2, images=8, requests=17,
              alphaLoads=2, alphaMaterials=1, alphaDraws=3)
SIZES = ((32, 24), (48, 36))


def frame(size):
    w, height = size
    body = zlib.compress(bytes(height*(3*w+1)))
    return fixture.png(w, height, middle=fixture.chunk(b"IDAT", body))


class Evidence(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.base = self.home/"helmet"
        self.base.mkdir(mode=0o700)
        self.pin = self.base/"original-scope.sha256"
        h.save(self.pin, b"a"*64)
        self.guard = Mock()
        self.bind = Mock(return_value=dict(binding="c"*64, patches=[]))
        self.input = dict.fromkeys(app.FIELDS, "private-value")
        self.input["scopeProof"] = "a"*64
        self.enterContext(patch.object(view, "VIEWS", SIZES))
        self.assemble = self.enterContext(patch.object(view, "assemble", return_value=({}, [], b"text")))
        self.enterContext(patch.object(view, "fingerprints", return_value=dict(module="f"*64)))
        self.samples = [(SAMPLE, frame(size)) for size in SIZES]
        self.observe = self.enterContext(patch.object(view, "run", AsyncMock(return_value=self.samples)))

    def send(self, **fields):
        return app.handoff(self.home, "test", "d"*40, dict(self.input, **fields), self.guard, self.bind)

    def test_preview_confirm_readback(self):
        seal = self.send()["seal"]
        self.assertFalse((self.base/"rooms").exists())
        out = self.send(confirm=seal)
        self.assertEqual(out["status"], "observed")
        self.assertTrue(out["verified"] and out["current"])
        self.assertFalse(out["readOnly"] or out["accepted"] or out["submitted"])
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        self.assertEqual(sum(call.args[1] for call in self.bind.call_args_list), 1)
        for p in (self.base/"rooms"/seal).iterdir():
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(b"private-value", p.read_bytes())
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.observe.assert_awaited_once()

    def test_missing_layer_is_retained_as_a_failure(self):
        sample = dict(SAMPLE, alphaLoads=0, alphaMaterials=0, alphaDraws=0)
        self.samples[0] = (sample, self.samples[0][1])
        seal = self.send()["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["views"][0]["code"], "ROOM_ALPHA")
        self.assertFalse((self.base/"rooms"/seal/"32.png").exists())
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))

    def test_partial_failure_survives_audit(self):
        self.samples[0] = ("ROOM_LOAD", None)
        seal = self.send()["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["views"][0]["code"], "ROOM_LOAD")
        self.assertIn("frame", result["views"][1])
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        self.assertFalse((self.base/"rooms"/seal/"32.png").exists())

    def test_reject_tampered_frame_and_foreign_input(self):
        seal = self.send()["seal"]
        for extra in (dict(confirm="q"), dict(confirm=seal, audit=seal),
                      dict(confirm=seal, credits=5), dict(confirm=seal, scene="different")):
            with self.assertRaises(ValueError):
                self.send(**extra)
        self.observe.assert_not_awaited()
        self.send(confirm=seal)
        path = self.base/"rooms"/seal/"32.png"
        path.write_bytes(frame(SIZES[1]))
        with self.assertRaises(ValueError):
            self.send(audit=seal)

    def test_pin_requires_private_original_and_no_alias(self):
        os.link(self.pin, self.base/"alias")
        with self.assertRaisesRegex(ValueError, "PRIVATE_FILE"):
            self.send()
        self.assemble.assert_not_called()

    def test_alpha_is_required_on_actual_inputs_and_schema_bound(self):
        old = {k: v for k, v in SAMPLE.items() if k not in view._ALPHA}
        view.validate(old, SIZES[0], legacy=True)
        with self.assertRaisesRegex(ValueError, "ROOM_STATS"):
            view.validate(old, SIZES[0])
        with self.assertRaisesRegex(ValueError, "ROOM_STATS"):
            view.validate(SAMPLE, SIZES[0], legacy=True)
        unloaded = dict(SAMPLE, alphaLoads=0, alphaMaterials=0, alphaDraws=0)
        with self.assertRaisesRegex(ValueError, "ROOM_ALPHA"):
            app._row(SIZES[0], unloaded, frame(SIZES[0]))
        for change in (dict(alphaLoads=0), dict(alphaMaterials=2), dict(alphaLoads=11),
                       dict(alphaDraws=0), dict(alphaDraws=6)):
            with self.assertRaisesRegex(ValueError, "ROOM_ALPHA"):
                view.validate(dict(SAMPLE, **change), SIZES[0])

    def test_draw_is_distinct_from_loaded(self):
        view.validate(dict(SAMPLE, drawnMask=0, modelsDrawn=0), SIZES[0])
        for change in [dict(modelUnique=1), dict(modelLoads=True), dict(modelErrors=1),
                       dict(pixels=0), dict(triangles=0), dict(colors=1), dict(loadedMask=2),
                       dict(draw=1), dict(sampledAt=2), dict(modelsDrawn=2), dict(images=7),
                       dict(requests=20), dict(textureLoads=12)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                view.validate(dict(SAMPLE, **change), SIZES[0])


class Admission(unittest.TestCase):
    def test_anchor_comparison_precedes_assembly(self):
        with patch.object(view.scope, "verify") as verify:
            with self.assertRaisesRegex(ValueError, "ROOM_ANCHOR"):
                view.assemble(dict(scopeProof="b"*64), b"a"*64)
            verify.assert_not_called()
            verify.return_value = dict(scopeProof="d"*64)
            req = dict.fromkeys(app.FIELDS, "a"*64)
            with self.assertRaisesRegex(ValueError, "ROOM_HISTORY"):
                view.assemble(req, b"a"*64)
            verify.return_value = dict(scopeProof="a"*64)
            with self.assertRaisesRegex(ValueError, "ROOM_DECODER"):
                view.assemble(req, b"a"*64)


if __name__ == "__main__":
    unittest.main()
