"""Bounded original-step trajectories on synthetic levels only."""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_jump as jump  # noqa: E402
import helmet_jump_test as examples  # noqa: E402
import helmet_physics_test as setup  # noqa: E402
import helmet_runner_test as rig  # noqa: E402

# An idle gap matters. Only an initial short followed by a delayed long wins.
CORE = examples.CORE.replace(b"s.ground=0;", b"""
    const n=Math.round(120*s.time);
    if(s.x===1&&n>=14&&s.vy===-2){s.status="won";return ["goal"]}
    if((s.x>=1||s.vy===-2)&&n>4){s.status="failed";return ["fall"]}
    s.x+=s.vy===-2?2:1;s.ground=0;""")
PLAN = dict(examples.plan(), rejump=True, courseLevel=1)


def run(core=CORE, plan=PLAN, contact=(0, 2)):
    runner = jump.runner(plan, expected=contact)
    script = ((core+examples.SCENE).decode().replace("export ", "") + """
      globalThis.MAOECore={init,step};globalThis.MAOEScene={levels};
      const run=""" + runner + ";try{console.log(JSON.stringify(run(" + json.dumps(plan) + (
        ")))}catch(e){console.log(JSON.stringify(e.message))}"))
    output = subprocess.check_output(
        [rig.NODE, "--input-type=commonjs", "--max-old-space-size=96", "-"],
        input=script.encode(), cwd=rig.TOOLS.parent, timeout=15,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})
    return json.loads(output)


class Course(unittest.TestCase):
    def test_release_path_uses_real_steps_and_omits_state(self):
        result = run()
        jump.validate_result(PLAN, result)
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["replays"], 2)
        self.assertGreaterEqual(len(result["releases"]), 2)
        self.assertGreater(result["releases"][0], 0)
        self.assertLess(result["releases"][-1], -12)
        self.assertGreaterEqual(result["frames"], 14)
        self.assertNotIn("switches", str(result))
        for extra in [dict(frames=1), dict(releases=[1, 1]), dict(level=2),
                      dict(releases=[1, -20000]), dict(releases=[True]),
                      dict(landings=999999), dict(completed=False), dict(replays=1),
                      dict(unknown=3), dict(end="FAILED")]:
            with self.assertRaisesRegex(ValueError, "JUMP_RESULT"):
                jump.validate_result(PLAN, dict(result, **extra))

    def test_no_credit_for_unreached_goal_or_divergence(self):
        stopped = run(CORE.replace(b'["goal"]', b'["fall"]').replace(b'"won"', b'"failed"'))
        jump.validate_result(PLAN, stopped)
        self.assertEqual((stopped["completed"], stopped["end"]), (0, "UNRESOLVED"))
        self.assertEqual(run(CORE.replace(b'["goal"]', b'[]')), "JUMP_EVENT")
        self.assertEqual(run(contact=(0, 3)), "JUMP_REPLAY")
        divergent = b"let issued=0;"+CORE.replace(b"switches:", b"marker:++issued,switches:")
        self.assertEqual(run(divergent), "JUMP_REPLAY")

    def test_only_fixed_queries(self):
        for level in (0, 9, True, 1., "1"):
            with self.assertRaises(ValueError):
                jump.validate(dict(PLAN, courseLevel=level))
        for other in (dict(PLAN, restLevel=1), dict(PLAN, steps=[]), dict(PLAN, rejump=False)):
            with self.assertRaises(ValueError):
                jump.validate(other)
        with self.assertRaises(ValueError):
            jump.runner(PLAN)

    def test_walk_into_goal_after_landing_and_no_terminal_from_a_wall(self):
        walking = CORE.replace(b"s.time+=dt;", b"""s.time+=dt;
        if(s.ground===0&&s.x>0){s.status="won";return ["goal"]}""")
        result = run(walking)
        jump.validate_result(PLAN, result)
        self.assertEqual((result["completed"], result["landings"]), (1, 1))
        self.assertEqual(len(result["releases"]), 1)
        self.assertEqual(run(walking.replace(b'["goal"]', b'["wall"]')), "JUMP_EVENT")

    def test_spring_must_be_followed_until_actual_landing(self):
        spring = CORE.replace(b"const n=", b"""
        if(s.x===0){s.x=-1;s.vy=-1;return ["spring"]}
        if(s.x===-1){s.x=0}
        const n=""")
        row = run(spring)
        jump.validate_result(PLAN, row)
        self.assertEqual((row["completed"], row["springs"]), (1, 1))
        self.assertEqual(row["landings"], 1)


class Handoff(unittest.TestCase):
    setup_probe = setup.Physics.setup_probe
    go = setup.Physics.go

    def test_course_parent_claim_and_replay(self):
        self.setup_probe(core=CORE)
        self.spec["plan"] = copy.deepcopy(PLAN)
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        del self.spec["plan"]["courseLevel"]
        parent = self.go(dict(self.req, confirm=self.go()["seal"]))
        self.spec["plan"]["courseLevel"] = 1
        preview = self.go()
        self.assertEqual(preview["parent"]["seal"], parent["seal"])
        report = self.go(dict(self.req, confirm=preview["seal"]))
        self.assertEqual(report["status"], "observed", report.get("code"))
        self.assertTrue(report["verified"] and report["current"])
        self.assertEqual(report["result"]["completed"], 1)
        self.assertFalse(report["accepted"] or report["submitted"] or report["modelCalls"])
        self.assertEqual(self.go({"audit": report["seal"]}), dict(report, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.req, confirm=preview["seal"]))
        self.spec["plan"]["courseLevel"] = 2
        self.assertNotEqual(self.go()["seal"], report["seal"])
        self.spec["plan"]["short"] = "X"
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        self.assertLess(len(h.canonical(report)), 4096)


if __name__ == "__main__":
    unittest.main()
