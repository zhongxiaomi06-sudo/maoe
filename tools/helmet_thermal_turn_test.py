"""Offline keyboard dial regression. All inputs are local synthetic fixtures."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_panel_test as panel  # noqa: E402

NUDGE = dict(x=305, y=658, degrees=5)
STATE = h.sha("稳定".encode())


def turn(key, target):
    return dict(action="key", key=key, settleReadout=True, thermalTarget=target, stateSha256=STATE)


def setup(test):
    panel.setup(test)
    path = test.modules / "scene.ts"
    source = path.read_bytes()
    # Accept only the expected start and the independently rounded turn endpoints.
    # No DOM key handlers, keyboard counters or readout writes live in this scene.
    for old, new in (
        (b"Math.abs(x-width/4)<3 && Math.abs(y-height/2)<3",
         b"x===305 && y===658"),
        (b"Math.abs(x-3*width/4)<3 && Math.abs(y-height/2)<3",
         b"Math.abs(x-304.58)<.01 && Math.abs(y-(score===0?667.59:648.41))<.01"),
        (b"return score ? (score===1? 69: 55.111111111111114):28",
         b"return score===1?29:28"),
        (b"return score===1?69:28", b"return score===1?29:28"),
        (br"return score===1?'\u8212\u9002':'\u7a33\u5b9a'", br"return '\u7a33\u5b9a'"),
    ):
        test.assertEqual(source.count(old), 1)
        source = source.replace(old, new)
    path.write_bytes(source)
    test.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
    test.req["surface"]["nudge"] = NUDGE.copy()
    for plan in test.req["plans"]:
        plan["steps"] = [
            panel.base.reading(28), dict(action="key", key="Tab"),
            turn("ArrowRight", 29), panel.base.reading(29, True),
            turn("ArrowLeft", 28), panel.base.reading(28, True),
            dict(action="click", selector="#restart"), panel.base.reading(28),
        ]


class ThermalTurn(unittest.TestCase):
    handoff = panel.Panel.handoff

    def test_turn_and_restart(self):
        setup(self)
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep")) for v in result["views"]
        ])
        self.assertEqual(result["seal"], preview["seal"])
        self.assertEqual(len(result["views"]), 2)
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"])
            self.assertEqual((view["actions"], view["assertions"], view["frames"]), (4, 4, 9))
            self.assertEqual(view["textTransitions"], 2)
            self.assertEqual(view["surface"]["rounds"], 2)
            self.assertEqual((view["surface"]["hits"], view["surface"]["presses"]), (0, 0))
            for index in (2, 4):
                step = view["steps"][index]
                self.assertIs(step["trusted"], True)
                self.assertIs(step["knobMatched"], True)
                self.assertTrue(h.browser.valid_readout_wait(
                    step["readoutWait"], thermal=True, matched=True,
                ))
                self.assertIs(view["steps"][index+1]["textTransition"], True)
                for field in ("trusted", "knobMatched", "readoutWait"):
                    changed = deepcopy(view)
                    del changed["steps"][index][field]
                    self.rejected(changed, plan)
                for field in ("snapped", "thermalMatched"):
                    changed = deepcopy(view)
                    changed["steps"][index]["readoutWait"][field] = False
                    self.rejected(changed, plan)
            changed = deepcopy(view)
            changed["steps"][1]["knobMatched"] = True
            self.rejected(changed, plan)
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])

    def rejected(self, view, plan):
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            h.check_view(view, plan, surface=True, thermal=True)

    def test_wrong_state_hash_fails_settle_and_audits_failure(self):
        setup(self)
        for plan in self.req["plans"]:
            plan["steps"][2]["stateSha256"] = h.sha("不同".encode())
        seal = self.handoff()["seal"]
        result = self.handoff(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(len(result["views"]), 2)
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertEqual((view.get("code"), view.get("failedStep"), view.get("failedAction")),
                             ("READOUT_TIMEOUT", 3, "key"))
            self.assertEqual(view.get("failedPhase"), "SETTLE_READOUT")
            self.assertEqual(view.get("frames"), 3)
            changed = dict(view, failedAction="up")
            self.rejected(changed, plan)
        audit = h.audit(self.store, "fixture", seal)
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])

    def test_reject_unbound_and_invalid_plans(self):
        setup(self)
        h.validate(self.req)
        no_focus = deepcopy(self.req)
        del no_focus["plans"][0]["steps"][1]
        with self.assertRaises(ValueError):
            h.validate(no_focus)
        conflict = deepcopy(self.req)
        steps = conflict["plans"][0]["steps"]
        steps.insert(2, dict(action="down", x=680, y=500))
        steps.insert(4, dict(action="up"))
        with self.assertRaises(ValueError):
            h.validate(conflict)
        for update in [
            dict(key="ArrowUp"), dict(key="Tab"), dict(key="Enter"),
            dict(settleReadout=False), dict(settleReadout=1), dict(thermalTarget=93),
            dict(thermalTarget=True), dict(thermalTarget=29.0), dict(stateSha256="not-a-hash"),
            dict(hold=True), dict(action="keydown"),
        ]:
            req = deepcopy(self.req)
            req["plans"][0]["steps"][2].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                h.validate(req)
        for missing in ("settleReadout", "thermalTarget", "stateSha256"):
            req = deepcopy(self.req)
            del req["plans"][0]["steps"][2][missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                h.validate(req)
        for missing in ("nudge", "thermal"):
            req = deepcopy(self.req)
            del req["surface"][missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                h.validate(req)


if __name__ == "__main__":
    unittest.main()
