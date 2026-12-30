"""Synthetic first-level rest and local handoff checks. Never launch a browser."""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_jump as jump  # noqa: E402
import helmet_jump_test as original  # noqa: E402
import helmet_landing_test as landing  # noqa: E402
import helmet_thread as worker  # noqa: E402
from helmet_physics_inputs_test import fixture  # noqa: E402

PLAN = dict(landing.PAIR, restLevel=1)
CORE = original.CORE.split(b"export function step")[0] + b"""
export function step(s,{action},dt){
  if(dt!==1/120||s.status!=="playing")throw Error("wrong step");
  s.time+=dt;
  if(s.ground===2||s.after){
    if(action!==null)throw Error("unexpected action");
    s.after=(s.after||0)+1;
    if(s.after>120)throw Error("past rest");
    /*REST*/
    return [];
  }
  if(s.ground!==-1){
    if(action!==(s.ground===0?"S":"L"))throw Error("wrong action");
    s.limit=action==="S"?102:24;
    s.ground=-1;s.tick=1;s.y=s.vy=-1;
    return ["jump"];
  }
  if(action!==null)throw Error("extra launch");
  if(++s.tick===s.limit){
    s.ground=s.limit===24?2:1;s.y=s.vy=0;
    return ["land"];
  }
  s.y=-Math.min(s.tick,s.limit-s.tick);
  s.vy=s.tick<=s.limit/2?-1:1;
  return s.tick===5&&s.limit===24?["wall"]:[];
}
"""


def run(idle="", *, core=CORE, expected=(102, 24), plan=PLAN, **kwargs):
    return landing.run(core.replace(b"/*REST*/", idle.encode()), expected=expected, plan=plan,
                       **kwargs)


class Rest(unittest.TestCase):
    def test_separate_route_exact_plan_and_bound_contact(self):
        old = jump.runner(landing.PLAN, expected=(2, 24)).encode()
        self.assertEqual(hashlib.sha256(old).hexdigest(),
                         "0b804e9cdf7f51ab5eba73e8f0d263c48ae538d379c59db7f31af517fb834ce7")
        for bad in [dict(PLAN, restLevel=v) for v in (0, 2, True, 1.0, None, "1")] + [
            dict(PLAN, springLevel=1), dict(PLAN, landingLevel=1), dict(PLAN, rest=1),
            dict(PLAN, expected=[102, 24]), dict(PLAN, parent="x"), dict(PLAN, rejump=1),
            dict(original.plan(), restLevel=1),
        ]:
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.runner(bad, expected=(102, 24))
        for bad in (None, [102, 24], (), (0, 24), (241, 24), (102, 23), (102, True), (2.0, 24)):
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.runner(PLAN, expected=bad)
        for bad in ((101, 24), (103, 24)):
            self.assertEqual(run(expected=bad), "JUMP_REPLAY")
        for limit in (23, 25):
            self.assertEqual(run(core=CORE.replace(b"?102:24", f"?102:{limit}".encode())),
                             "JUMP_REPLAY")
        self.assertEqual(run(core=CORE.replace(b"?102:24", b"?2:24"),
                             expected=(2, 24))["series"][0]["short"], 2)

    def test_exactly_two_replays_no_input_during_rest(self):
        counted = CORE.replace(b"return {level", b"++starts;return {level").replace(
            b"s.time+=dt", b"++steps;s.time+=dt")
        out = run(core=counted, extra="let starts=0,steps=0;",
                  assertion='if(starts!==2||steps!==492)throw Error("count")')
        jump.validate_result(PLAN, out)
        self.assertEqual(out, dict(
            levels=1, hz=120, limit=240, replays=2, consistent=True, completed=1, restLimit=120,
            series=[dict(level=1, settle=0, short=102, long=24, phase="REST", rest=120,
                         supported=120, still=120, walls=0, end="STABLE", cause="NONE")]))
        self.assertLessEqual(len(worker.canonical(out)), 2500)

    def test_support_and_motion_are_not_interchangeable(self):
        for code, end, supported, still, walls in [
            ("s.x++;", "SUPPORTED", 120, 0, 0),
            ("s.vx=1;", "SUPPORTED", 120, 0, 0),
            ("s.y++;", "SUPPORTED", 120, 0, 0),
            ('if(s.after===3){s.x++;return ["wall","wall"]}', "SUPPORTED", 120, 119, 1),
            ("if(s.after===120)s.ground=1;", "UNSTABLE", 119, 119, 0),
            ('if(s.after===1){s.ground=-1;s.vy=-1;return ["spring"]}'
             'if(s.after===2){s.ground=2;s.vy=0;return ["land"]}', "UNSTABLE", 119, 119, 0),
            ("s.ground=-1;s.vy=1;", "UNSTABLE", 0, 0, 0),
        ]:
            with self.subTest(code=code):
                out = run(code)
                jump.validate_result(PLAN, out)
                row = out["series"][0]
                self.assertEqual((row["end"], row["supported"], row["still"], row["walls"]),
                                 (end, supported, still, walls))

    def test_terminal_event_must_match_and_end_the_run(self):
        for frame, status, events, cause in [
            (1, "failed", '"hurt"', "HURT"), (17, "failed", '"fall"', "FALL"),
            (42, "failed", '"fall","hurt"', "BOTH"), (120, "won", '"goal"', "GOAL"),
        ]:
            out = run(f'if(s.after==={frame}){{s.status="{status}";return [{events}]}}')
            jump.validate_result(PLAN, out)
            row = out["series"][0]
            self.assertEqual((row["end"], row["cause"], row["rest"], row["supported"]),
                             (status.upper(), cause, frame, frame-1))
        for code in [
            's.status="won";', 's.status="failed";', 'return ["goal"];', 'return ["fall"];',
            's.status="won";return ["goal","hurt"];', 's.status="failed";return ["goal"];',
            'return ["jump"];', 'return ["spring"];', 'return ["spring","land"];',
            'return ["arbitrary"];', 'if(s.after===1)s.ground=-1;else s.ground=2;',
        ]:
            self.assertEqual(run(code), "JUMP_EVENT")

    def test_trace_compares_restart_and_keeps_event_order(self):
        changed = CORE.replace(b"active:undefined", b"active:++counter")
        self.assertEqual(run(core=changed, extra="let counter=0;"), "JUMP_REPLAY")
        for code in [
            "if(s.after===66)s.switches[0].active=++counter;",
            'if(s.after===4)return ++counter===1?["wall"]:["wall","wall"];',
            'if(s.after===2){s.status="failed";'
            'return ++counter===1?["fall","hurt"]:["hurt","fall"]}',
            "if(s.after===120)s.level.id=7;",
        ]:
            self.assertEqual(run(code, extra="let counter=0;"), "JUMP_REPLAY")
        self.assertEqual(run("s.x=NaN;"), "JUMP_STATE")
        self.assertEqual(run("s.time=0;"), "JUMP_STATE")
        self.assertEqual(run('throw Error("untrusted detail");'), "JUMP_STEP")

    def test_closed_result(self):
        out = run()
        for changes in [dict(restLimit=True), dict(replays=1), dict(completed=False),
                        dict(consistent=1), dict(series=[]), dict(trace=[])]:
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(PLAN, dict(out, **changes))
        for changes in [dict(rest=119), dict(rest=121), dict(still=119), dict(supported=119),
                        dict(phase="LONG"), dict(cause="FALL"), dict(end="UNSTABLE"),
                        dict(end="WON", cause="GOAL"), dict(end="FAILED", cause="NONE"),
                        dict(walls=121), dict(still=-1), dict(level=True), dict(settle=1),
                        dict(short=0), dict(long=25), dict(x=1), dict(end=[])]:
            bad = dict(out, series=[dict(out["series"][0], **changes)])
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(PLAN, bad)


class Handoff(unittest.TestCase):
    go = landing.Handoff.go

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.spec = fixture(self.store, CORE)
        self.spec["plan"] = PLAN.copy()
        self.bind = Mock(return_value=dict(binding="d"*64, patches=[]))
        self.observe = Mock(side_effect=AssertionError("unexpected execution"))

    def paired(self):
        self.spec["plan"] = landing.PAIR.copy()
        parent = self.go(confirm=self.go()["seal"], outcome=run(plan=landing.PAIR, expected=None))
        self.spec["plan"] = PLAN.copy()
        self.observe = Mock(side_effect=AssertionError("unexpected execution"))
        return parent

    def test_original_parent_independent_claim_and_unchanged_sibling(self):
        with self.assertRaisesRegex(ValueError, "^JUMP_PARENT$"):
            self.go()
        parent = self.paired()
        self.spec["plan"] = landing.PLAN.copy()
        sibling = self.go(confirm=self.go()["seal"], outcome=run(plan=landing.PLAN))
        self.spec["plan"] = PLAN.copy()
        self.observe = Mock(side_effect=AssertionError("unexpected execution"))
        preview = self.go()
        self.assertEqual(preview["parent"], sibling["parent"])
        self.assertEqual(preview["parent"]["seal"], parent["seal"])
        self.assertNotEqual(preview["seal"], sibling["seal"])
        for old in [parent, sibling]:
            with self.assertRaisesRegex(ValueError, "^APPROVAL$"):
                self.go(confirm=old["seal"])
        self.observe.assert_not_called()
        report = self.go(confirm=preview["seal"], outcome=run())
        self.assertEqual(self.observe.call_args.kwargs, {"contact": (102, 24)})
        self.assertEqual(report["status"], "observed")
        self.assertTrue(report["executed"] and report["verified"] and report["current"])
        self.assertFalse(report["accepted"] or report["submitted"] or report["modelCalls"])
        for obj in [parent, sibling, report]:
            self.assertEqual(self.go(audit=obj["seal"]), dict(obj, readOnly=True))
        with self.assertRaisesRegex(ValueError, "^ALREADY_STARTED$"):
            release = "c"*40
            self.go(release=release, confirm=self.go(release=release)["seal"])
        self.observe.assert_called_once()

    def test_parent_mismatch_and_receipt_cannot_substitute_another_flight(self):
        parent = self.paired()
        with self.assertRaisesRegex(ValueError, "^JUMP_PARENT$"):
            self.spec["plan"].update(short="L", long="S")
            self.go()
        self.spec["plan"] = PLAN.copy()
        self.observe.assert_not_called()
        changed = run()
        changed["series"][0]["short"] = 101
        report = self.go(confirm=self.go()["seal"], outcome=changed)
        self.assertEqual((report["status"], report["code"]), ("blocked", "JUMP_REPLAY"))
        self.assertEqual(self.go(audit=report["seal"]), dict(report, readOnly=True))
        file = self.store / "helmet" / "computations" / parent["seal"] / "receipt.sha256"
        file.write_bytes(b"0"*64)
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            self.go(audit=report["seal"])


if __name__ == "__main__":
    unittest.main()
