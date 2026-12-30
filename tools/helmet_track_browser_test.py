"""Offline diagnostic from a synthetic linked graph. No use of game art or accounts."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_jump_test as synthetic  # noqa: E402
import helmet_physics_inputs_test as physics  # noqa: E402
import helmet_surface_test as base  # noqa: E402


def plan(w, hgt):
    def seen(selector, number):
        return dict(action="assert", selector="#"+selector,
                    textSha256=h.sha(str(number).encode()), visible=True)

    def press(name):
        return dict(action="click", selector="#"+name)

    steps = [
        dict(action="wait", selector="#surface"), seen("round", 1), seen("jump", 0),
        dict(action="key", key="Space", ms=60), dict(seen("short", 1), textTransition=True),
        seen("jump", 1), dict(action="wait", selector="#landed"), seen("returned", 1),
        press("restart"), seen("round", 2), seen("jump", 0),
        dict(action="assert", selector="#landed", visible=False),
        dict(action="drag", x=w//4, y=hgt//2, toX=w//4+1, toY=hgt//2, ms=400),
        dict(seen("long", 1), textTransition=True), seen("jump", 1),
        dict(action="wait", selector="#landed"), seen("returned", 1),
        press("level8"), seen("level", 8), seen("round", 3), seen("jump", 0),
    ]
    return dict(width=w, height=hgt, steps=steps, subdirectory=True)


class TrackBrowser(unittest.TestCase):
    handoff = base.Surface.handoff

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        linked = physics.fixture(self.store, synthetic.CORE)
        self.req = dict(source=linked["source"], modules=linked["modules"],
                        runner=dict(sha256=linked["sha256"], expected=linked["expected"],
                                    plan=synthetic.plan(), holdMs=220),
                        plans=[plan(1366, 768), plan(1920, 1080)])

    def test_no_images_or_unsealed_logic(self):
        from helmet_track import spec

        self.assertEqual(spec(self.req)["expected"], self.req["runner"]["expected"])
        for field in ("orders", "issues", "relative", "data", "early"):
            with self.assertRaises(ValueError):
                h.validate(dict(self.req, **{field: []}))
        with self.assertRaisesRegex(ValueError, "PHYSICS_BUNDLE"):
            self.handoff(runner=dict(self.req["runner"], expected="b"*64))

    def test_real_space_mouse_and_restart(self):
        pre = self.handoff()
        self.assertEqual((pre["files"], pre["sourceModules"], pre["scope"]), (3, 9, "track"))
        result = self.handoff(confirm=pre["seal"])
        for view in result["views"]:
            self.assertTrue(view["ok"], (view.get("code"), view.get("failedStep")))
        self.assertEqual(result["status"], "observed")
        self.assertEqual(result["next"], "REVIEW_PHYSICS")
        proof = h.audit(self.store, "fixture", pre["seal"], current_release="d"*40)
        self.assertTrue(proof["verified"])
        self.assertFalse(proof["accepted"])


if __name__ == "__main__":
    unittest.main()
