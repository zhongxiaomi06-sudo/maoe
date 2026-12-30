"""Fixed illustrated air press. Disposable physics, drawing and local evidence only."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_airpress as air  # noqa: E402
import helmet_illustrated_test as base  # noqa: E402

# Keep the actual 120 Hz runner, original input listeners and browser clock.
CORE = base.sim.CORE.replace(b'return ["jump"];', b"""
    s.remaining=action==="S"?102:30;
    return ["jump"];""").replace(b"s.ground=0;", b"""
    if(--s.remaining>0)return [];
    s.ground=0;""")


def legacy(plans):
    old = copy.deepcopy(plans)
    for plan in old:
        steps = plan["steps"]
        del steps[2]["airStart"]
        del steps[3]["ms"], steps[5]["ms"]
        steps.insert(2, dict(action="key", key="Space", ms=60))
    return old


class AirPress(base.Setup):
    def setUp(self):
        with patch.object(base.sim, "CORE", CORE):
            super().setUp()
        self.req["plans"] = air.plans()

    def test_only_the_complete_pair_accepts_the_extra_input(self):
        pair = self.req["plans"]
        base.page.validate(self.req)
        old = legacy(pair)
        base.page.validate(dict(self.req, plans=old))
        with self.assertRaises(ValueError):
            base.h.browser.validate_plan(pair[0])
        with self.assertRaises(ValueError):
            base.page.validate(dict(self.req, plans=[pair[0], old[1]]))
        original = copy.deepcopy(self.req["original"])
        original["runner"]["holdMs"] = 221
        with self.assertRaises(ValueError):
            base.page.validate(dict(self.req, original=original))
        for index, edit in (
            (2, dict(airStart=1)), (2, dict(airStart=False)), (2, dict(x=684)),
            (2, dict(shortKey=True)), (3, dict(ms=4999)), (5, dict(ms=4999)),
            (3, dict(selector="#landed")), (6, dict(textSha256=base.h.sha(b"1"))),
            (12, dict(visible=True)),
        ):
            changed = copy.deepcopy(pair)
            changed[0]["steps"][index].update(edit)
            with self.subTest(index=index, edit=edit), self.assertRaises(ValueError):
                base.page.validate(dict(self.req, plans=changed))
        self.assertEqual(self.calls, 0)

    def test_two_trusted_inputs_one_capture_and_strict_receipts(self):
        pair = self.req["plans"]
        old = legacy(pair)
        previous = self.send(plans=old)
        preview = self.send()
        self.assertEqual(previous["zip"], preview["zip"])
        self.assertNotEqual(previous["seal"], preview["seal"])
        seal = preview["seal"]
        report = self.send(confirm=seal)
        self.assertEqual(report["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in report["views"]
        ])
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
        self.assertEqual(self.calls, 1)
        self.assertEqual(len(report["views"]), 2)
        for plan, before, view in zip(pair, old, report["views"]):
            self.assertEqual((len(view["steps"]), view["frames"]), (13, 14))
            self.assertEqual((view["actions"], view["inputActions"]), (2, 3))
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                base.h.check_view(dict(view, inputActions=2), plan)
            self.assertEqual(view["steps"][2]["action"], "down")
            for flag in ("shortKey", "airStart"):
                self.assertIs(view["steps"][2][flag], True)
                for value in (False, 1, None):
                    forged = copy.deepcopy(view)
                    if value is None:
                        del forged["steps"][2][flag]
                    else:
                        forged["steps"][2][flag] = value
                    with self.subTest(flag=flag, value=value), self.assertRaises(ValueError):
                        base.h.check_view(forged, plan)
            with self.assertRaises(ValueError):
                base.h.check_view(view, before)
            # Even a matching mount digest cannot grant an ordinary down the extra proof.
            plain = air.ordinary(plan)
            rebound = dict(view, mountSha256=base.h.browser.mount_digest(
                view["viewport"], plain["steps"], view["sha256"]))
            with self.assertRaises(ValueError):
                base.h.check_view(rebound, plain)


class ShortFlight(unittest.TestCase):
    def test_landed_between_the_launch_check_and_the_press(self):
        # Use the existing one-tick synthetic jump. Simulate the observer's
        # capture and bubble order around the actual in-memory input handlers.
        base.DrawingClock.run_checks(self, r"""
setImmediate(async()=>{
  surface.localName="canvas";
  const addEventListener=(type,fn,{capture})=>{
    const target=type==="pointerdown"?surface:window;
    target.addEventListener(type,fn);
    if(capture)target.events.unshift(target.events.pop());
  };
  const desktopTarget=sel=>nodes[sel.slice(1)].hidden?"ABSENT":"VISIBLE";
  assert.equal(__ARM__,true);
  key("down");clock=60;key("up");at(69);
  assert.equal(nodes.jump.textContent,"1");
  assert.equal(await globalThis.waitAirLaunch(),true);
  at(79);
  assert.equal(nodes.returned.textContent,"1");
  assert.equal(await globalThis.waitAirLaunch(),false);
  mouse("down");
  assert.equal(nodes.pressure.hidden,false);
  assert.equal(globalThis.airPressSample(),false);
  at(330);assert.equal(nodes.releaseNow.hidden,true);
  mouse("cancel");window.fire("pagehide");
});
""".replace("__ARM__", air.ARM))


if __name__ == "__main__":
    unittest.main()
