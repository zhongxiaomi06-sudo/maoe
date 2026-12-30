"""One bound physical continuation. All states and events below are synthetic."""

import copy
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_jump as jump  # noqa: E402
import helmet_jump_test as original  # noqa: E402


def plan():
    return dict(original.plan(), rejump=True, springLevel=6)


def inject(body):
    return original.CORE.replace(b"  if(s.ground===-1){", body + b"\n  if(s.ground===-1){")


CORE = inject(b"""
  if(s.level.id===6&&s.ground===-1){
    if(s.rise){
      s.rise=false;
      s.y=-3;
      return [];
    }
    if((s.contacts||0)<1){
      s.contacts=(s.contacts||0)+1;
      s.rise=true;
      s.vy=-2;
      s.y=0;
      return ["spring"];
    }
  }
""")


def run(core=CORE, *, expected=(0, 2), extra="", assertion="", config=None):
    with patch.object(jump, "RUNNER", jump.runner(plan(), expected=expected)):
        return original._run(core, config=plan() if config is None else config, extra=extra,
                             assertion=assertion)


class Spring(unittest.TestCase):
    def test_old_scripts_and_isolated_opt_in(self):
        old = dict(original.plan(), rejump=True)
        for request, digest in [
            (original.plan(), "151b299f548c03f8b3831bd9904052880d8df0e31681b1059466ec10261dc154"),
            (old, "1ae1f0a3c18f6f4549ccd8bb985cdc63592a53c7a0ca6b06ce4e678f4bd51dd5"),
        ]:
            self.assertEqual(hashlib.sha256(jump.runner(request).encode()).hexdigest(), digest)
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.runner(request, expected=(0, 2))
        for bad in (0, 9, True, 6.0, None, "6"):
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.validate(dict(plan(), springLevel=bad))
        for bad in (dict(plan(), rejump=1), dict(original.plan(), springLevel=6),
                    dict(plan(), expected=[0, 2])):
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.validate(bad)
        for expected in (None, [], [0, 2], (0,), (0, 2, 1), (False, 2), (0, 2.0), (0, 1),
                         (0, 241), (-1, 2), (241, 2)):
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.runner(plan(), expected=expected)
        with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
            jump.runner(dict(plan(), springLevel=1), expected=(2, 2))
        self.assertEqual(run(config=old), "JUMP_PLAN")
        self.assertEqual(run(config=dict(plan(), springLevel=7)), "JUMP_PLAN")

    def test_linked_prior_and_exact_two_replays(self):
        paired = dict(original.plan(), rejump=True)
        with patch.object(jump, "RUNNER", jump.runner(paired)):
            prior = original._run(CORE, config=paired)
        jump.validate_result(paired, prior)
        row = prior["series"][5]
        self.assertEqual(prior["completed"], 7)
        self.assertEqual((row["phase"], row["end"]), ("SHORT", "SPRING"))
        core = CORE.replace(b"return {level", b"""
          if(level.id!==6)throw Error("other level");
          starts++;return {level""").replace(b"s.time+=dt;", b"actions.push(action);s.time+=dt;")
        out = run(core, expected=(row["settle"], row["short"]),
                  extra="let starts=0,actions=[];", assertion="""
            const one=["S",null,null,null,"L",null];
            if(starts!==2||JSON.stringify(actions)!==JSON.stringify([...one,...one]))
              throw Error("sequence mismatch");
        """)
        jump.validate_result(plan(), out)
        self.assertEqual(out, dict(levels=1, hz=120, replays=2, limit=240, consistent=True,
                                   completed=1, series=[dict(
                                       level=6, settle=0, short=2, bounce=2, long=2, springs=1,
                                       phase="LONG", end="LAND", shortHeight="SAME",
                                       longHeight="SAME")]))
        with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
            jump.validate_result(plan(), prior)
        with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
            jump.validate_result(paired, out)

    def test_first_contact_mismatch_stops_without_extra_step(self):
        guard = CORE.replace(b"s.rise=false;", b'throw Error("past boundary");')
        self.assertEqual(run(guard, expected=(0, 3)), "JUMP_REPLAY")
        late = guard.replace(b"if((s.contacts||0)<1)", b"""
            if(s.tick)throw Error("extra step");
            s.tick=true;return [];
            if((s.contacts||0)<1)""")
        self.assertEqual(run(late), "JUMP_REPLAY")
        self.assertEqual(run(original.CORE), "JUMP_REPLAY")
        self.assertEqual(run(expected=(1, 2)), "JUMP_REPLAY")

    def test_pinned_late_contact_and_last_allowed_frame(self):
        for target in (102, 240):
            delayed = CORE.replace(b"if((s.contacts||0)<1){", b"""
              if((s.contacts||0)<1){
                s.flying=(s.flying||1)+1;
                if(s.flying<""" + str(target).encode() + b")return [];")
            out = run(delayed, expected=(0, target))
            jump.validate_result(plan(), out)
            self.assertEqual(out["completed"], 1)
            self.assertEqual(out["series"][0]["short"], target)
            self.assertEqual(run(delayed, expected=(0, target-1)), "JUMP_REPLAY")

    def test_initial_airborne_wait_and_relative_heights(self):
        core = CORE.replace(b"ground:0", b"ground:-1,opening:true").replace(
            b"if(s.rise){", b"""
            if(s.opening){s.opening=false;s.ground=0;return ["land"]}
            if(s.rise){""")
        core = core.replace(b"s.y=s.vy=0;", b"s.y=s.landed?1:-1;s.vy=0;s.landed=true;")
        self.assertEqual(run(core), "JUMP_REPLAY")
        self.assertEqual(run(core, expected=(2, 2)), "JUMP_REPLAY")
        out = run(core, expected=(1, 2))
        jump.validate_result(plan(), out)
        row = out["series"][0]
        self.assertEqual((row["settle"], row["shortHeight"], row["longHeight"]),
                         (1, "HIGHER", "LOWER"))

    def test_bounded_repeated_springs_and_one_during_long_jump(self):
        for cap, count, end, frames in [(2, 2, "LAND", 4), (3, 3, "LAND", 6),
                                        (4, 4, "SPRING_LIMIT", 6)]:
            out = run(CORE.replace(b"||0)<1", f"||0)<{cap}".encode()))
            jump.validate_result(plan(), out)
            row = out["series"][0]
            self.assertEqual((row["springs"], row["end"], row["bounce"]), (count, end, frames))
            self.assertEqual(out["completed"], int(end == "LAND"))
        core = CORE.replace(b"if(action!==null){", b"""
          if(action==="L")s.long=true;
          if(action!==null){""").replace(b"||0)<1", b"||0)<(s.long?2:1)")
        out = run(core)
        jump.validate_result(plan(), out)
        row = out["series"][0]
        self.assertEqual((row["springs"], row["long"], row["end"]), (2, 4, "LAND"))

    def test_real_trajectory_and_contact_guards(self):
        for old, new, error in [
            (b's.vy=-2;', b's.vy=0;', "JUMP_STATE"),
            (b's.vy=-2;', b's.vy=1;', "JUMP_STATE"),
            (b's.y=0;', b's.y=-2;', "JUMP_STATE"),
            (b's.y=-3;', b's.y=0;', "JUMP_STATE"),
            (b's.y=s.vy=0;', b's.y=0;s.vy=1;', "JUMP_STATE"),
            (b's.vy=-2;', b's.ground=1;', "JUMP_EVENT"),
            (b'["spring"]', b'["spring","land"]', "JUMP_EVENT"),
            (b'["spring"]', b'["spring","jump"]', "JUMP_EVENT"),
            (b'["land"]', b'[]', "JUMP_EVENT"),
            (b'["land"]', b'["private"]', "JUMP_EVENT"),
            (b's.y=-3;', b's.y=-3;if(++n===2)s.switches[0].active=true;', "JUMP_REPLAY"),
            (b's.y=-3;', b's.y=-3;s.time=2*dt;', "JUMP_STATE"),
        ]:
            with self.subTest(new=new):
                self.assertEqual(run(CORE.replace(old, new), extra="let n=0;"), error)

    def test_interrupted_sequences_never_count_as_complete(self):
        for marker, addition, phase, end, frames in [
            (b"if(s.rise){", b's.status="won";return ["goal","spring"];', "BOUNCE", "WON", 1),
            (b"if(s.rise){", b's.status="failed";return ["fall","spring"];',
             "BOUNCE", "FAILED", 1),
            (b"if(s.rise){", b"return [];", "BOUNCE", "LIMIT", 240),
            (b"if(action!==null){", b'if(action==="L")return [];', "LONG", "NO_LAUNCH", 1),
            (b"if(action!==null){", b'if(action==="L"){s.status="failed";return ["hurt"]}',
             "LONG", "FAILED", 1),
        ]:
            out = run(CORE.replace(marker, marker + addition))
            jump.validate_result(plan(), out)
            self.assertEqual(out["completed"], 0)
            row = out["series"][0]
            self.assertEqual((row["phase"], row["end"], row[phase.lower()]), (phase, end, frames))
            self.assertIsNone(row["longHeight"])
            self.assertEqual(row["shortHeight"], "SAME" if phase == "LONG" else None)

    def test_only_bounded_anonymous_evidence(self):
        valid = run()
        for change in [dict(completed=False), dict(levels=8), dict(consistent=1),
                       dict(series=[]), dict(replays=True), dict(level=6)]:
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), dict(valid, **change))
        for change in [dict(short=1), dict(short=2.0), dict(bounce=1), dict(level=7),
                       dict(settle=True), dict(springs=0), dict(springs=True), dict(springs=2),
                       dict(phase="BOUNCE"), dict(end="other"), dict(y=0), dict(long=1),
                       dict(longHeight=None), dict(shortHeight="else"), dict(long=241)]:
            bad = copy.deepcopy(valid)
            bad["series"][0].update(change)
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), bad)
        for change in [dict(end="NO_LAUNCH", long=2), dict(end="LIMIT", long=239),
                       dict(end="SPRING_LIMIT", springs=3), dict(end="FAILED", long=1, springs=2)]:
            bad = copy.deepcopy(valid)
            bad.update(completed=0)
            bad["series"][0].update(change, longHeight=None)
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), bad)


if __name__ == "__main__":
    unittest.main()
