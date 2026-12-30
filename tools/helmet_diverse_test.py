"""Synthetic counterexamples for alternative landing search. No project data."""

import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_course_test as course  # noqa: E402
import helmet_jump as jump  # noqa: E402

PLAN = dict(course.PLAN, diversify=True)

# The tempting ledges are farther right, but the only exit is via a leftward
# landing on a high ledge. The same position also has dead-end arrival times.
DETOUR = course.examples.CORE.replace(b's.ground=0;\n    s.y=s.vy=0;\n    return ["land"];', b"""
    const n=Math.round(120*s.time);
    if(s.x<0&&s.vx<0&&n>=20&&s.vy===-2){s.status="won";return ["goal"]}
    if(s.x!==0){s.status="failed";return ["fall"]}
    if(s.vy===-1){
      s.x=-20;s.ground=1;s.y=-40;s.vx=n>=9&&n<=23?-1:1;
    }else{
      s.x=100+30*(n%7);s.ground=2+n%7;s.y=0;s.vx=1;
    }
    s.vy=0;return ["land"];
    """)

# A hazard at a single instant forces a release outside the old schedule.
WINDOW = course.examples.CORE.replace(b"s.ground=0;", b"""
    const n=Math.round(120*s.time);
    if(n===19&&s.vy===-2){s.status="won";return ["goal"]}
    if(n!==2||s.vy!==-1){s.status="failed";return ["hurt"]}
    s.ground=0;""")


# Long airborne segments, narrow landings and a periodic hazard. These
# synthetic values test progress through many successive choices.
STAIRS = b"""
export function init(level){
  return {level,ground:0,x:0,y:0,vx:0,vy:0,time:0,status:"playing",age:0};
}
export function step(s,{action},dt){
  s.time+=dt;
  if(action!==null){
    if(s.ground===-1)throw Error("double jump");
    s.ground=-1;s.age=action==="L"?130:102;s.vy=-1;
    return ["jump"];
  }
  s.x+=1;
  if(s.ground===-1){
    if(--s.age>0)return [];
    const g=Math.floor((s.x+15)/138);
    if(g>=16){s.status="won";return ["goal"]}
    if(s.x!==102&&(Math.abs(s.x-g*138)>15||Math.round(s.time*120)%104<15)){
      s.status="failed";return ["hurt"]
    }
    s.ground=s.x===102?1:g;
    s.y=-10*s.ground;s.vy=0;
    return ["land"];
  }
  if(s.x>s.ground*138+20){s.status="failed";return ["fall"]}
  return [];
}
"""


def search(core):
    row = course.run(core, plan=PLAN)
    jump.validate_result(PLAN, row)
    return row


class Diverse(unittest.TestCase):
    def test_original_program_is_unchanged(self):
        old = jump.runner(course.PLAN, expected=(0, 2))
        self.assertEqual(hashlib.sha256(old.encode()).hexdigest(),
                         "e7de6d9346e3089034997522347d0a0e3b781529872fac800a4b84c6ca33ae84")

    def test_backtrack_direction_and_timing(self):
        old = course.run(DETOUR)
        jump.validate_result(course.PLAN, old)
        self.assertEqual(old["end"], "UNRESOLVED")
        row = search(DETOUR)
        self.assertEqual(row, search(DETOUR))
        self.assertEqual((row["end"], row["replays"], row["depth"]), ("WON", 2, 2))
        self.assertGreaterEqual(row["platforms"], 3)
        self.assertGreaterEqual(row["frontier"], 2)
        first, second = row["releases"]
        self.assertTrue(8 <= first <= 22 and second <= -19)
        self.assertNotIn("switches", str(row))

    def test_sparse_landing_revisits_between_samples(self):
        self.assertEqual(course.run(WINDOW)["end"], "UNRESOLVED")
        result = search(WINDOW)
        self.assertEqual(result["releases"][-1], -18)
        self.assertEqual((result["frames"], result["replays"]), (19, 2))

    def test_multi_platform_run_and_step_budget(self):
        row = course.run(STAIRS, plan=PLAN, contact=(0, 103))
        jump.validate_result(PLAN, row)
        self.assertEqual((row["end"], row["platforms"], row["replays"]), ("WON", 16, 2))
        self.assertEqual(len(row["releases"]), 16)
        self.assertGreater(row["frames"], 2000)
        # With repeated long airborne arcs, exploration hits the step
        # budget in the middle of a trial, not the release-count cap.
        flat = course.examples.CORE.replace(b"s.ground=-1;", b"s.ground=-1;s.age=124;")
        flat = flat.replace(b"s.ground=0;", b"if(--s.age>0)return [];s.ground=0;")
        out = course.run(flat, plan=PLAN, contact=(0, 125))
        jump.validate_result(PLAN, out)
        self.assertEqual((out["end"], out["steps"]), ("UNRESOLVED", 400000))
        self.assertLess(out["attempts"], 4096)

    def test_limits_and_coverage_tampering(self):
        row = search(course.examples.CORE)
        self.assertEqual(row["end"], "UNRESOLVED")
        self.assertEqual(row["platforms"], 1)
        self.assertEqual(row["frontier"], row["attempts"])
        self.assertTrue(row["steps"] == 400000 or row["attempts"] == 4096)
        won = search(DETOUR)
        for changes in [
            dict(depth=True), dict(depth=1), dict(depth=65), dict(platforms=0),
            dict(frontier=-1), dict(frontier=0), dict(frontier=won["attempts"]+1),
            dict(platforms=won["steps"]-won["attempts"]+2), dict(frontier=1.0),
            dict(depth=3, frontier=1), dict(steps=won["attempts"]), dict(positions=[]),
        ]:
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "JUMP_RESULT"):
                jump.validate_result(PLAN, dict(won, **changes))
        with self.assertRaises(ValueError):
            jump.validate_result(course.PLAN, won)
        with self.assertRaises(ValueError):
            jump.validate_result(PLAN, course.run(DETOUR))

    def test_terminal_agreement_and_parent_contact_are_required(self):
        self.assertEqual(course.run(DETOUR.replace(b'["goal"]', b'[]'), plan=PLAN), "JUMP_EVENT")
        self.assertEqual(course.run(DETOUR, plan=PLAN, contact=(0, 3)), "JUMP_REPLAY")
        divergent = b"let issued=0;"+DETOUR.replace(b"switches:", b"marker:++issued,switches:")
        self.assertEqual(course.run(divergent, plan=PLAN), "JUMP_REPLAY")


if __name__ == "__main__":
    unittest.main()
