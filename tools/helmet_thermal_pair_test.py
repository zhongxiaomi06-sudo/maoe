"""Supplemental thermal routes use the original package and synthetic local scenes."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_cooling_floor_test as floor  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_thermal_turn_test as turn  # noqa: E402
from helmet_surface_test import reading  # noqa: E402
from helmet_thermal_test import request  # noqa: E402

SIZES = ((1280, 720), (1440, 900))
DEFAULT = ((1366, 768), (1920, 1080))


def plan(width, height, mode):
    if mode == "keys":
        steps = [
            reading(28), dict(action="key", key="Tab"),
            turn.turn("ArrowRight", 29), reading(29, True),
            turn.turn("ArrowLeft", 28), reading(28, True),
            dict(action="click", selector="#restart"), reading(28),
        ]
    else:
        points = [dict(action="move" if i else "down", y=height//2,
                       x=round(width/2 + (i-2) * 390 * height / (8*844))) for i in range(5)]
        hot = dict(action="up", settleReadout=True, thermalTarget=68,
                   stateSha256=h.sha("舒适".encode()))
        steps = [reading(28), *points, hot]
        if mode == "ceiling":
            steps += [dict(points[0], takeover=True, ceiling=True), *deepcopy(points[1:]),
                      dict(hot, thermalTarget=92, stateSha256=turn.STATE), reading(92)]
        else:
            steps.append(dict(action="assert", selector="#reading"))
    return dict(width=width, height=height, steps=steps)


def pair(mode="heat", sizes=SIZES):
    req = request()
    req["surface"]["nudge"] = turn.NUDGE.copy()
    req["plans"] = [plan(w, h, mode) for w, h in sizes]
    return req


class ThermalPair(unittest.TestCase):
    handoff = turn.ThermalTurn.handoff

    def test_exact_controls_and_paired_assertions(self):
        for mode in ("keys", "heat", "ceiling"):
            req = pair(mode)
            original = deepcopy(req)
            pins = h.validate(req)
            self.assertEqual(h.validate(pair(mode, DEFAULT)), pins)
            self.assertEqual(h.validate(dict(req, plans=req["plans"][::-1])), pins)
            self.assertEqual(req, original)
            for index, mutation in (
                (2 if mode == "keys" else 6, dict(stateSha256="1"*64)),
                (3 if mode == "keys" else -1, dict(textSha256="f"*64)),
            ):
                changed = deepcopy(req)
                changed["plans"][1]["steps"][index].update(mutation)
                with self.subTest(mode=mode, i=index), self.assertRaises(ValueError):
                    h.validate(changed)
            invalid = deepcopy(req)
            if mode == "ceiling":
                invalid["plans"][1]["steps"][8]["x"] += 1
            elif mode == "keys":
                invalid["plans"][1]["steps"][3].pop("textTransition")
            else:
                invalid["plans"][1]["steps"][-1] = reading(68, True)
            with self.assertRaises(ValueError):
                h.validate(invalid)

    def test_logical_canvas_bounds_and_euclidean_error(self):
        req = pair()
        # Both base samples are at the canvas center. At height 900, two CSS
        # pixels per axis individually pass but the Euclidean distance fails.
        center = req["plans"][1]["steps"][3]
        center["x"] += 2
        h.validate(req)
        center["y"] += 2
        with self.assertRaises(ValueError):
            h.validate(req)
        with self.assertRaises(ValueError):
            stage.validate(req)
        for w, height in SIZES:
            outside = plan(w, height, "heat")
            outside["steps"][2]["x"] = 12
            with self.assertRaises(ValueError):
                h.browser.validate_plan(outside, numeric_surface=True, thermal=True)
        old = pair(sizes=DEFAULT)
        old["plans"][1]["steps"][3]["x"] += 50
        h.validate(old)

    def test_refuse_orphans_mixed_hosts_and_overlays(self):
        req = pair()
        a, b = req["plans"]
        for views in ([a], [a, a], [a, pair(sizes=DEFAULT)["plans"][1]],
                      [a, pair("keys")["plans"][1]], [a, pair("ceiling")["plans"][1]],
                      [a, dict(b, height=901)], [a, dict(b, geometry={"body": 1})],
                      [dict(p, subdirectory=True) for p in (a, b)]):
            with self.assertRaises(ValueError):
                h.validate(dict(req, plans=views))
        for key in ("surface", "factory", "source", "modules"):
            bad = deepcopy(req)
            del bad[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                h.validate(bad)
        for key in ("nudge", "thermal"):
            bad = deepcopy(req)
            del bad["surface"][key]
            with self.assertRaises(ValueError):
                h.validate(bad)
        doubled = deepcopy(req)
        doubled["surface"].update(width=780, height=1688)
        doubled["modules"]["plane"]["projection"]["sizes"].append([780, 1688])
        with self.assertRaises(ValueError):
            h.validate(doubled)
        for key in ("paint", "survey", "touch", "hooks", "fit", "dial", "workshop",
                    "data", "licenses", "mapping", "orders"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                h.validate(dict(req, **{key: [] if key == "orders" else {}}))
        for flags in ({}, dict(numeric_surface=True), dict(thermal=True), dict(survey=True),
                      dict(touch={}), dict(numeric_surface=True, thermal=True, dial=True)):
            with self.assertRaises(ValueError):
                h.browser.validate_plan(a, **flags)

    def test_only_bound_physical_routes(self):
        for mode, i, change in [
            ("heat", 1, dict(action="hover", selector="#surface")),
            ("heat", 6, dict(thermalTarget=69)), ("heat", 6, dict(thermalTarget=68.0)),
            ("heat", 6, dict(settleReadout=1)), ("heat", 3, dict(x=True)),
            ("keys", 2, dict(key="ArrowLeft")), ("keys", 6, dict(selector="#surface")),
            ("keys", 1, dict(ms=50)), ("keys", 4, dict(thermalTarget=30)),
            ("ceiling", 7, dict(ceiling=False)), ("ceiling", 12, dict(thermalTarget=91)),
        ]:
            req = pair(mode)
            for p in req["plans"]:
                p["steps"][i].update(change)
            with self.subTest(mode=mode, i=i), self.assertRaises(ValueError):
                h.validate(req)
        for mode in ("keys", "heat", "ceiling"):
            req = pair(mode)
            for p in req["plans"]:
                p["steps"].append(reading(28))
            with self.assertRaises(ValueError):
                h.validate(req)

    def test_reject_wrong_browser_package_and_scope_before_launch(self):
        req = pair()
        files = {name: b"synthetic" for name in (
            "index.html", "maoe-core.js", "maoe-factory.js", "maoe-surface.js",
            "NOTICE.txt", "LICENSE.txt",
        )}
        with patch.object(h.browser, "_run") as run:
            for remove in files:
                with self.subTest(remove=remove), self.assertRaises(ValueError):
                    subset = {k: v for k, v in files.items() if k != remove}
                    h.browser.observe_desktop(subset, req["plans"][0], evidence=True,
                                              surface=req["surface"])
            for data, opts in [(dict(files, extra=b"x"), {"evidence": True}),
                               (files, {}), (files, dict(evidence=True, accents={}))]:
                with self.assertRaises(ValueError):
                    h.browser.observe_desktop(data, req["plans"][0], surface=req["surface"], **opts)
            run.assert_not_called()

    def verify_browser(self, mode):
        original = self.handoff(plans=pair(mode, DEFAULT)["plans"])
        plans = pair(mode)["plans"]
        preview = self.handoff(plans=plans)
        self.assertEqual(original["sha256"], preview["sha256"])
        self.assertNotEqual(original["seal"], preview["seal"])
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.handoff(plans=plans, confirm=original["seal"])
        result = self.handoff(plans=plans, confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in result["views"]
        ])
        self.assertTrue(result["current"] and result["verified"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        self.assertEqual(h.audit(self.store, "fixture", result["seal"])["views"], result["views"])
        for row, p in zip(result["views"], plans, strict=True):
            self.assertEqual(row["viewport"], dict(width=p["width"], height=p["height"]))
            self.assertEqual(row["frames"], 1 + len(p["steps"]))
            self.assertNotIn("subdirectory", row)
            for step, event in zip(p["steps"], row["steps"], strict=True):
                if step.get("settleReadout"):
                    self.assertIs(event["readoutWait"]["thermalMatched"], True)
                if step.get("ceiling"):
                    self.assertIs(event["takeoverWait"]["headroom"], True)

    def test_keyboard_synthetic_desktop(self):
        turn.setup(self)
        self.verify_browser("keys")

    def test_mouse_and_takeover_synthetic_desktop(self):
        floor.setup(self)
        path = self.modules / "scene.ts"
        source = path.read_bytes()
        for before, after in (
            (b"let stamp=0", b"let paused=0,stamp=0"),
            (b"const elapsed=performance.now()-stamp",
             b"const elapsed=(paused||performance.now())-stamp"),
            (b"69-Math.max(0,elapsed-10000-lag)/50",
             b"(score===1?68:92)-Math.max(0,elapsed-10000-lag)/500"),
            (b"return held;", b"if(held)paused=performance.now();return held;"),
            (b"stamp=performance.now();score=advance(score,generation)",
             b"paused=0;stamp=performance.now();score=advance(score,generation)"),
        ):
            self.assertEqual(source.count(before), 1)
            source = source.replace(before, after)
        path.write_bytes(source)
        self.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
        self.req["surface"]["nudge"] = turn.NUDGE.copy()
        self.verify_browser("heat")
        self.verify_browser("ceiling")


if __name__ == "__main__":
    unittest.main()
