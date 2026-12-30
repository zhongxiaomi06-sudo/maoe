"""Exercise the desktop instrument panel with a synthetic canvas and local test factory."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_plane_test as plane  # noqa: E402
import helmet_surface_test as base  # noqa: E402
from helmet_thermal_test import request  # noqa: E402


def setup(view):
    # Plane expressions belong to an inert synthetic constructor. The 2D test canvas
    # below exercises the separate display and lifecycle, not 3D ray picking.
    sample = plane.SCENE.replace(b"const hit={x,y};", b"""
        const picker=new three.Raycaster();
        """ + plane.DEPTH + b"""
        const hit=new three.Vector3();""").replace(
            b"if(x<0)", b"if(!picker.ray.intersectPlane(ground,hit))").replace(
                b"export function mount(", b"function projectionFixture(")
    scene = sample + base.SCENE.replace(
        b"readValue(){check();return score}",
        b"""readValue(){check();return score ? (score===1? 69: 55.111111111111114):28},
        actual(){check();return score===1?69:28},
        idle(){check();return score?6:0},
        state(){check();return score===1?'\\u8212\\u9002':'\\u7a33\\u5b9a'}""")
    base.Surface.fixture(view, scene)
    view.req = request()
    note = b"Copyright Synthetic Authors. Additional test notice for an isolated fixture."
    h.save(view.entry / "NOTICE.txt", note)
    view.req["factory"]["notices"]["NOTICE.txt"] = h.sha(note)
    view.req["modules"]["plane"]["sceneSha256"] = h.sha(scene)
    for plan in view.req["plans"]:
        plan["subdirectory"] = True
        for i, value in [(1, 28), (3, 69), (4, 69), (6, 28), (8, 55.1), (9, 55.1)]:
            plan["steps"][i] = base.reading(value, i in (3, 6, 8))


class Panel(unittest.TestCase):
    handoff = base.Surface.handoff

    def snapping(self, *, outside=False, goal=False, reject=None):
        setup(self)
        file = self.modules / "scene.ts"
        source = file.read_bytes().replace(b"let score=0", b"let stamp=0, score=0").replace(
            b"score=advance(score,generation)", b"stamp=performance.now();score=1").replace(
            b"return score ? (score===1? 69: 55.111111111111114):28",
            b"return score ? 69.003+0.036*Math.exp(-(performance.now()-stamp)/120):28")
        if outside:
            source = source.replace(b"69.003+", b"69.006+")
        if goal:
            # State text may match early. The rounded temperature is not the
            # source of truth and may not complete the wait by itself.
            raw = (b"68.39" if reject == "temperature" else
                   b"(performance.now()-stamp>880?68.51:68.39)")
            source = source.replace(b"return score===1?69:28", b"return score===1?"+raw+b":28")
        file.write_bytes(source)
        self.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
        for plan in self.req["plans"]:
            drag = plan["steps"][2]
            plan["steps"] = [
                base.reading(28),
                dict(action="down", x=drag["x"], y=drag["y"]),
                dict(action="move", x=drag["toX"], y=drag["toY"]),
                dict(action="up", settleReadout=True),
                base.reading(69, True),
            ]
            if goal:
                plan["steps"][3].update(
                    thermalTarget=69, stateSha256=h.sha(
                        ("稳定" if reject == "state" else "舒适").encode()
                    ),
                )
        return self.handoff(confirm=self.handoff()["seal"])

    def test_require_bound_raw_temperature_and_state(self):
        result = self.snapping(goal=True)
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"], (view.get("code"), view.get("failedStep")))
            mark = view["steps"][3]["readoutWait"]
            self.assertIs(mark["thermalMatched"], True)
            self.assertFalse(h.browser.valid_readout_wait(mark, thermal=True))
            changed = deepcopy(view)
            del changed["steps"][3]["readoutWait"]["thermalMatched"]
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(changed, plan, surface=True, thermal=True)
            for key, bad in (("thermalTarget", 93), ("thermalTarget", True),
                             ("stateSha256", "not-a-digest"), ("stateSha256", None)):
                tampered = deepcopy(plan)
                tampered["steps"][3][key] = bad
                with self.assertRaises(ValueError):
                    h.browser.validate_plan(tampered, numeric_surface=True, thermal=True)
            with self.assertRaises(ValueError):
                h.browser.validate_plan(plan, numeric_surface=True)

    def test_wrong_raw_temperature_rejects_rounded_match(self):
        result = self.snapping(goal=True, reject="temperature")
        for v in result["views"]:
            self.assertEqual((v.get("code"), v.get("failedStep")), ("READOUT_TIMEOUT", 4))
            self.assertEqual(v.get("failedPhase"), "SETTLE_TEMPERATURE")
            self.assertEqual(v.get("frames"), 4)

    def test_wrong_original_label_rejects_right_temperature(self):
        result = self.snapping(goal=True, reject="state")
        for v in result["views"]:
            self.assertEqual((v.get("code"), v.get("failedStep")), ("READOUT_TIMEOUT", 4))
            self.assertEqual(v.get("failedPhase"), "SETTLE_STATE")
            self.assertEqual(v.get("frames"), 4)

    def test_snap_checks_the_raw_input_not_the_rounded_label(self):
        result = self.snapping()
        self.assertEqual(result["status"], "observed", [r.get("code") for r in result["views"]])
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            wait = view["steps"][3]["readoutWait"]
            self.assertIs(wait["snapped"], True)
            self.assertTrue(h.browser.valid_readout_wait(wait, thermal=True))
            self.assertFalse(h.browser.valid_readout_wait(wait))
            for invalid in [None, False, 1, "true"]:
                changed = deepcopy(view)
                probe = changed["steps"][3]["readoutWait"]
                if invalid is None:
                    del probe["snapped"]
                else:
                    probe["snapped"] = invalid
                with self.assertRaisesRegex(ValueError, "CHANGED"):
                    h.check_view(changed, plan, surface=True, thermal=True)

    def test_constant_rounded_label_outside_tolerance_never_qualifies(self):
        result = self.snapping(outside=True)
        self.assertEqual(result["status"], "blocked")
        for view in result["views"]:
            self.assertEqual(view.get("code"), "READOUT_TIMEOUT")
            self.assertEqual(view.get("failedStep"), 4)
            self.assertEqual(view.get("frames"), 4)

    def test_synthetic_markup_binding(self):
        setup(self)
        self.assertEqual(self.handoff()["status"], "preview")

    def test_dual_desktop_reading_and_reset(self):
        setup(self)
        preview = self.handoff()
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["seal"], preview["seal"])
        for v in result["views"]:
            self.assertTrue(v["ok"], (v.get("code"), v.get("failedStep")))
            self.assertEqual((v["frames"], v["actions"], v["textTransitions"]), (11, 3, 3))
            self.assertTrue(v["subdirectory"])
            self.assertEqual([v["surface"][k] for k in ("rounds", "hits", "presses")],
                             [2, 2, 2])
        self.assertEqual(result["status"], "observed")
        proof = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(proof["verified"])
        self.assertFalse(proof["accepted"])


if __name__ == "__main__":
    unittest.main()
