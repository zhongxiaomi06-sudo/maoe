"""Synthetic terminal cooling observation, with no application data or dependencies."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_cooling_plan_test as sample  # noqa: E402
import helmet_panel_test as panel  # noqa: E402

FLOOR = {"action": "cool", "floor": True}


def floor_request():
    req = sample.request()
    for plan in req["plans"]:
        plan["steps"] = deepcopy([sample.DOWN, sample.MOVE, sample.HOT, FLOOR])
    return req


def setup(test):
    panel.setup(test)
    path = test.modules / "scene.ts"
    # A continuously moving setpoint from 10 s to 12.05 s. The measured
    # temperature follows 0.8 s later. Only the latter repaints the test canvas.
    curve = b"""
    let stamp=0, painted=false;
    function falling(lag){
        const elapsed=performance.now()-stamp;
        return score?Math.max(28,69-Math.max(0,elapsed-10000-lag)/50):28
    }
    let score=0"""
    actual = b"""
        const value=falling(800);
        if(score && value===28 && !painted){
            ctx.fillStyle="#3d966b";
            ctx.fillRect(0,0,node.width/2,node.height);
            painted=true;
        }
        return value"""
    source = path.read_bytes()
    for old, new in (
        (b"let score=0", curve),
        (b"score=advance(score,generation)",
         b"stamp=performance.now();score=advance(score,generation)"),
        (b"return score ? (score===1? 69: 55.111111111111114):28", b"return falling(0)"),
        (b"return score===1?69:28", actual),
        (b"return score?6:0", b"return score?(performance.now()-stamp)/1000:0"),
    ):
        test.assertEqual(source.count(old), 1)
        source = source.replace(old, new)
    path.write_bytes(source)
    test.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
    for plan in test.req["plans"]:
        drag = plan["steps"][2]
        plan["steps"] = [
            panel.base.reading(28),
            dict(action="down", x=drag["x"], y=drag["y"]),
            dict(action="move", x=drag["toX"], y=drag["toY"]),
            dict(action="up", settleReadout=True, thermalTarget=69,
                 stateSha256=h.sha("舒适".encode())),
            FLOOR.copy(),
        ]


class CoolingFloor(unittest.TestCase):
    handoff = panel.Panel.handoff

    def test_closed_terminal_pair(self):
        req = floor_request()
        h.validate(req)
        ordinary = deepcopy(req)
        for plan in ordinary["plans"]:
            plan["steps"][-1] = sample.COOL.copy()
            plan["steps"].append(dict(action="wait", selector="#reading"))
        h.validate(ordinary)
        for change in ("tail", "unpaired", "absent", "integer", "false", "extra", "no-hot",
                       "gap", "not-hot", "no-settle", "no-state", "second-wait"):
            invalid = deepcopy(req)
            for index, plan in enumerate(invalid["plans"]):
                steps = plan["steps"]
                if change == "tail":
                    steps.append(dict(action="wait", selector="#reading"))
                elif change == "unpaired" and index == 1:
                    steps[-1] = sample.COOL.copy()
                elif change == "absent" and index == 0:
                    steps.pop()
                elif change == "integer":
                    steps[-1]["floor"] = 1
                elif change == "false":
                    steps[-1]["floor"] = False
                elif change == "extra":
                    steps[-1]["ms"] = 500
                elif change == "no-hot":
                    steps[-2] = dict(action="up")
                elif change == "gap":
                    steps.insert(-1, dict(action="wait", selector="#reading"))
                elif change == "not-hot":
                    steps[-2]["thermalTarget"] = 63
                elif change == "no-settle":
                    del steps[-2]["settleReadout"]
                elif change == "no-state":
                    del steps[-2]["stateSha256"]
                elif change == "second-wait":
                    steps[:0] = deepcopy(sample.STEPS)
            with self.subTest(change=change), self.assertRaises(ValueError):
                h.validate(invalid)

    def test_floor_and_ordinary_receipts_cannot_be_exchanged(self):
        ordinary = sample.plan()
        terminal = deepcopy(ordinary)
        terminal["steps"][-1] = FLOOR.copy()
        old = sample.receipt()
        new = deepcopy(old)
        new["steps"][-1]["coolingWait"]["floor"] = True
        for view, plan in ((old, ordinary), (new, terminal)):
            h.check_view(view, plan, surface=True, thermal=True)
        for view, plan in ((old, terminal), (new, ordinary)):
            with self.assertRaises(ValueError):
                h.check_view(view, plan, surface=True, thermal=True)
        for key, value in (("floor", 1), ("floor", False), ("floor", None), ("raw", 28),
                           ("sameRound", False), ("cooled", False), ("crossed", False),
                           ("frames", True), ("elapsedMs", 0)):
            bad = deepcopy(new)
            bad["steps"][-1]["coolingWait"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                h.check_view(bad, terminal, surface=True, thermal=True)

    def test_original_capture_after_both_readings_reach_floor(self):
        setup(self)
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep")) for v in result["views"]
        ])
        self.assertEqual(len(result["views"]), 2)
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"])
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (6, 3, 1))
            rows = view["surfaceFrames"]
            self.assertEqual(len(rows), 6)
            self.assertTrue(all(r["pixels"]["nonUniform"] for r in rows))
            self.assertTrue(all(r["round"] == 1 for r in rows))
            self.assertEqual([r["hits"] for r in rows], [0, 0, 1, 1, 1, 1])
            self.assertEqual([r["presses"] for r in rows], [0, 0, 1, 1, 1, 1])
            self.assertTrue(rows[-1]["ready"] and rows[-1]["changed"])
            self.assertNotEqual(rows[-2]["pixels"]["sha256"], rows[-1]["pixels"]["sha256"])
            self.assertIs(view["steps"][-2]["readoutWait"]["thermalMatched"], True)
            wait = view["steps"][-1]["coolingWait"]
            self.assertEqual(set(wait), {"elapsedMs", "frames", "sameRound", "crossed",
                                         "cooled", "floor"})
            for flag in ("sameRound", "crossed", "cooled", "floor"):
                self.assertIs(wait[flag], True)
            self.assertIs(type(wait["elapsedMs"]), int)
            self.assertIs(type(wait["frames"]), int)
            self.assertGreaterEqual(wait["frames"], 2)
            self.assertGreater(wait["elapsedMs"], 0)
            h.check_view(view, plan, surface=True, thermal=True)
            for field in ("round", "hits", "presses"):
                bad = deepcopy(view)
                bad["surfaceFrames"][-1][field] += 1
                with self.subTest(field=field), self.assertRaises(ValueError):
                    h.check_view(bad, plan, surface=True, thermal=True)
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])


if __name__ == "__main__":
    unittest.main()
