"""Synthetic fixed-contact observations and local handoffs. Never launch a browser."""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_jump as jump  # noqa: E402
import helmet_jump_test as original  # noqa: E402
import helmet_thread as worker  # noqa: E402
from helmet_physics_inputs_test import fixture  # noqa: E402

PAIR = dict(original.plan(), rejump=True)
PLAN = dict(PAIR, landingLevel=1)
CORE = original.CORE.split(b"export function step")[0] + b"""
export function step(s,{action},dt){
  if(dt!==1/120)throw Error("wrong step");
  s.time+=dt;
  if(action!==null){
    if(s.ground!==(action==="S"?0:8))throw Error("wrong ground");
    s.limit=action==="S"?2:24;
    s.ground=-1;s.tick=1;s.vy=-1;s.y=-2;
    return ["jump"];
  }
  if(s.level.id===6)return ["spring"];
  if(++s.tick===s.limit){
    s.vy=0;
    if(s.limit===2){s.ground=8;s.y=-1;return ["land"];}
    s.ground=0;s.y=0;
    return ["wall","land"];
  }
  s.y=-1-Math.min(s.tick,24-s.tick);
  s.vy=s.tick<=12?-1:1;
  return s.tick===5?["wall","wall"]:[];
}
"""


def run(core=CORE, *, expected=(2, 24), plan=PLAN, **opts):
    with patch.object(jump, "RUNNER", jump.runner(plan, expected=expected)):
        opts.setdefault("config", plan)
        return original._run(core, **opts)


class Landing(unittest.TestCase):
    def test_old_runner_bytes_and_exact_opt_in(self):
        for request, contact, digest in [
            (original.plan(), None,
             "151b299f548c03f8b3831bd9904052880d8df0e31681b1059466ec10261dc154"),
            (PAIR, None, "1ae1f0a3c18f6f4549ccd8bb985cdc63592a53c7a0ca6b06ce4e678f4bd51dd5"),
            (dict(PAIR, springLevel=6), (0, 2),
             "221bcfe9777d27bacb3d4dfc1902ef1be3ca6e66c645d1ae945a51343130acb8"),
        ]:
            script = jump.runner(request, expected=contact)
            self.assertEqual(hashlib.sha256(script.encode()).hexdigest(), digest)
        for bad in (0, 2, True, 1.0, None, "1"):
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.validate(dict(PLAN, landingLevel=bad))
        for bad in (dict(original.plan(), landingLevel=1), dict(PLAN, rejump=1),
                    dict(PLAN, springLevel=6), dict(PLAN, expected=[2, 24]),
                    dict(PLAN, contact=[2, 24]), dict(PLAN, parent="x")):
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.validate(bad)
        for contact in (None, [], [2, 24], (1, 24), (2, 23), (2, 25), (2, 24.0),
                        (False, 24), (241, 24), (2,), (0, 2, 24)):
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.runner(PLAN, expected=contact)
        self.assertEqual(run(config=PAIR), "JUMP_PLAN")
        self.assertEqual(run(config=dict(PLAN, landingLevel=2)), "JUMP_PLAN")
        with patch.object(worker.probe, "_run") as browser:
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                worker.probe.observe(CORE, worker.sha(CORE), PLAN)
            browser.assert_not_called()

    def test_two_full_replays_without_disclosing_values(self):
        parent = run(plan=PAIR, expected=None)
        jump.validate_result(PAIR, parent)
        self.assertEqual(parent["completed"], 7)
        core = CORE.replace(b"return {level,", b"++starts;return {level,").replace(
            b"s.time+=dt;", b"++steps;s.time+=dt;")
        out = run(core, extra="let starts=0,steps=0;",
                  assertion='if(starts!==2||steps!==52)throw Error("unexpected count")')
        jump.validate_result(PLAN, out)
        row = out["series"][0]
        self.assertEqual(row, dict(
            parent["series"][0], originGround="SAME", originHeight="SAME",
            shortTrace=dict(ground="OTHER", height="HIGHER", peakStep=1, preVy="UP",
                            lastMove="DOWN", walls=0, wallOnLand=False, clock="MATCH"),
            longTrace=dict(ground="OTHER", height="LOWER", peakStep=12, preVy="DOWN",
                           lastMove="DOWN", walls=2, wallOnLand=True, clock="MATCH")))
        for key in ("x", "y", "vy", "status", "time", "switches", "tick", "playing"):
            self.assertNotIn(json.dumps(key), json.dumps(out))
        self.assertLessEqual(len(worker.canonical(out)), 2500)

    def test_positions_clock_and_velocity_are_separate_categories(self):
        for y, height, move, origin in [
            (-3, "HIGHER", "UP", "HIGHER"), (-2, "HIGHER", "SAME", "HIGHER"),
            (-1, "SAME", "DOWN", "HIGHER"), (0, "LOWER", "DOWN", "SAME"),
            (1, "LOWER", "DOWN", "LOWER"),
        ]:
            core = CORE.replace(b"s.ground=0;s.y=0;", f"s.ground=8;s.y={y};".encode())
            core = core.replace(b"s.time+=dt;", b"s.time+=s.tick===22?2*dt:dt;")
            core = core.replace(b"s.tick<=12?-1:1", b"s.tick<=12?-1:0")
            out = run(core)
            jump.validate_result(PLAN, out)
            row = out["series"][0]
            self.assertEqual((row["originGround"], row["originHeight"]), ("OTHER", origin))
            trace = row["longTrace"]
            self.assertEqual((trace["height"], trace["lastMove"], trace["ground"]),
                             (height, move, "SAME"))
            self.assertEqual((row["shortTrace"]["clock"], trace["clock"], trace["preVy"]),
                             ("MATCH", "DIFFERENT", "ZERO"))

    def test_first_contact_is_a_hard_boundary(self):
        self.assertEqual(run(expected=(3, 24)), "JUMP_REPLAY")
        # A later step would throw. The runner must stop at the bound, not search beyond it.
        late = CORE.replace(b"if(++s.tick===s.limit){", b"""
          if(s.tick===24)throw Error("overran");
          if(++s.tick===s.limit && s.limit===2){""")
        self.assertEqual(run(late), "JUMP_REPLAY")
        for old, new, error in [
            (b"?2:24;", b"?2:23;", "JUMP_REPLAY"),
            (b"s.ground=0;s.y=0;", b"s.ground=0;s.y=-13;", "JUMP_STATE"),
            (b"s.ground=0;s.y=0;", b"s.ground=0;s.vy=1;", "JUMP_STATE"),
            (b"s.ground=0;s.y=0;", b"s.ground=0;s.time-=dt;", "JUMP_STATE"),
            (b"s.ground=0;s.y=0;", b"s.ground=0;s.time=Infinity;", "JUMP_STATE"),
            (b"s.ground=0;s.y=0;", b"s.ground=-1;s.y=0;", "JUMP_EVENT"),
            (b"s.ground=0;s.y=0;", b's.status="won";', "JUMP_REPLAY"),
            (b's.limit=action', b'if(action==="L")return [];s.limit=action', "JUMP_LAUNCH"),
            (b'["wall","land"]', b'["wall"]', "JUMP_EVENT"),
            (b'["wall","land"]', b'["hurt","land"]', "JUMP_EVENT"),
            (b'["wall","land"]', b'["spring","land"]', "JUMP_EVENT"),
            (b'["wall","land"]', b'["jump","land"]', "JUMP_EVENT"),
            (b'["wall","land"]', b'["private"]', "JUMP_EVENT"),
            (b's.y=-1-Math.min', b'if(s.tick===9&&++n===2)s.switches[0].active=true;'
             b's.y=-1-Math.min', "JUMP_REPLAY"),
            (b'["wall","wall"]', b'(++n===1?["wall"]:["wall","wall"])', "JUMP_REPLAY"),
        ]:
            with self.subTest(new=new):
                self.assertEqual(run(CORE.replace(old, new), extra="let n=0;"), error)

    def test_closed_result_schema(self):
        out = run()
        bad = copy.deepcopy(out)
        bad["series"][0]["shortTrace"]["preVy"] = "ZERO"
        with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
            jump.validate_result(PLAN, bad)
        for change in [dict(completed=True), dict(replays=1), dict(series=[]),
                       dict(levels=8), dict(consistent=1)]:
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(PLAN, dict(out, **change))
        for change in [dict(short=1), dict(long=23), dict(long=24.0), dict(level=2),
                       dict(phase="SHORT"), dict(end="FAILED"), dict(settle=False),
                       dict(originGround=0), dict(originHeight="UP"), dict(status="playing")]:
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(PLAN, dict(out, series=[dict(out["series"][0], **change)]))
        for change in [dict(peakStep=True), dict(peakStep=24), dict(peakStep=0),
                       dict(peakStep=23, lastMove="SAME"), dict(ground=0), dict(ground="SAME"),
                       dict(height="HIGHER"), dict(height="SAME"), dict(clock=True),
                       dict(lastMove=1), dict(preVy=0), dict(y=0), dict(walls=25),
                       dict(walls=0), dict(walls=24, wallOnLand=False), dict(wallOnLand=1)]:
            bad = copy.deepcopy(out)
            bad["series"][0]["longTrace"].update(change)
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(PLAN, bad)


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.spec = fixture(self.store, CORE)
        self.spec["plan"] = PLAN.copy()
        self.bind = Mock(return_value=dict(binding="d"*64, patches=[]))
        self.observe = Mock(side_effect=AssertionError("unexpected execution"))

    def go(self, *, release="b"*40, confirm=None, audit=None, outcome=None):
        request = {"audit": audit} if audit else {"physics": self.spec}
        if confirm:
            request["confirm"] = confirm
        if outcome is not None:
            self.observe = Mock(return_value=outcome)
        return worker.handoff(self.store, "test", release, request, self.bind, Mock(),
                              observe=self.observe)

    def paired(self, core=CORE):
        self.spec["plan"] = PAIR.copy()
        previous = "a"*40
        parent = self.go(release=previous, confirm=self.go(release=previous)["seal"],
                         outcome=run(core, expected=None, plan=PAIR))
        self.spec["plan"] = PLAN.copy()
        self.observe = Mock(side_effect=AssertionError("unexpected execution"))
        return parent

    def test_exact_lineage_one_claim_and_read_only_parent(self):
        with self.assertRaisesRegex(ValueError, "^JUMP_PARENT$"):
            self.go()
        parent = self.paired()
        self.assertEqual(parent["code"], "JUMP_INCOMPLETE")
        self.assertEqual(parent["result"]["completed"], 7)
        folder = self.store / "helmet" / "computations" / parent["seal"]
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        # Parent work folders may be gone. Only the temporary names can differ.
        for base, item in (("modules", self.spec["modules"]), ("incoming", self.spec)):
            anchor = self.store / "helmet" / base
            (anchor / item["source"]).rename(anchor / "new")
            item["source"] = "new"
        self.spec["plan"].update(short="L", long="S")
        with self.assertRaisesRegex(ValueError, "^JUMP_PARENT$"):
            self.go()
        self.spec["plan"] = PLAN.copy()
        self.bind.return_value["binding"] = "b"*64
        with self.assertRaisesRegex(ValueError, "^JUMP_PARENT$"):
            self.go()
        self.bind.return_value["binding"] = "d"*64
        preview = self.go()
        self.assertEqual(preview["parent"], dict(seal=parent["seal"], settle=0, short=2, long=24,
                                                  receipt=worker.sha(before["report.json"])))
        self.assertEqual(self.go(audit=parent["seal"])["status"], "historical")
        with self.assertRaisesRegex(ValueError, "^APPROVAL$"):
            self.go(confirm=parent["seal"])
        self.observe.assert_not_called()
        report = self.go(confirm=preview["seal"], outcome=run())
        self.assertEqual(report["status"], "observed")
        self.assertEqual(report["parent"], preview["parent"])
        self.assertTrue(report["current"] and report["verified"] and report["executed"])
        self.assertFalse(report["accepted"] or report["submitted"] or report["modelCalls"])
        self.assertEqual(self.observe.call_args.kwargs, {"contact": (2, 24)})
        self.assertEqual(self.go(audit=report["seal"]), dict(report, readOnly=True))
        newer = self.go(release="c"*40)
        with self.assertRaisesRegex(ValueError, "^ALREADY_STARTED$"):
            self.go(release="c"*40, confirm=newer["seal"])
        self.observe.assert_called_once()
        self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})
        claim = worker.claim_key(json.loads(before["manifest.json"]))
        marker = folder.parent / "claims" / (claim + ".done")
        for file in (marker, folder / "report.json", folder / "receipt.sha256"):
            data = file.read_bytes()
            file.write_bytes(b"0"*64)
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                self.go(audit=report["seal"])
            file.write_bytes(data)
        marker.unlink()
        with self.assertRaisesRegex(ValueError, "^JUMP_PARENT$"):
            self.go(audit=report["seal"])

    def test_another_length_in_parent_cannot_be_substituted(self):
        parent = self.paired(CORE.replace(b"?2:24;", b"?2:23;"))
        self.assertEqual(parent["result"]["series"][0]["long"], 23)
        with self.assertRaisesRegex(ValueError, "^JUMP_PARENT$"):
            self.go()
        self.observe.assert_not_called()

    def test_different_first_flight_on_return_is_blocked(self):
        self.paired()
        out = run()
        out["series"][0]["short"] = 3
        jump.validate_result(PLAN, out)
        report = self.go(confirm=self.go()["seal"], outcome=out)
        self.assertEqual((report["status"], report["code"]), ("blocked", "JUMP_REPLAY"))
        self.assertIsNone(report["executed"])
        self.assertEqual(self.go(audit=report["seal"]), dict(report, readOnly=True))


if __name__ == "__main__":
    unittest.main()
