"""Pure synthetic continuity checks, with no files, browsers or project fixtures."""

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
    return dict(original.plan(), rejump=True)


def run(core=original.CORE, extra="", assertion="", config=None):
    # Reuse the synthetic Node harness, including its named export getters.
    with patch.object(jump, "RUNNER", jump.runner(plan())):
        return original._run(core, config=plan() if config is None else config, extra=extra,
                             assertion=assertion)


def inject(body):
    return original.CORE.replace(b"s.time+=dt;", b"s.time+=dt;\n" + body)


class Rejump(unittest.TestCase):
    def test_fixed_opt_in_and_original_runner(self):
        script = jump.runner(original.plan())
        self.assertEqual(hashlib.sha256(script.encode()).hexdigest(),
                         "151b299f548c03f8b3831bd9904052880d8df0e31681b1059466ec10261dc154")
        for value in [False, 1, None, "true", []]:
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                jump.runner(dict(plan(), rejump=value))
        with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
            jump.validate(dict(plan(), sequence=["L", "S"]))
        self.assertEqual(run(config=original.plan()), "JUMP_PLAN")
        self.assertEqual(run(config=dict(plan(), rejump=1)), "JUMP_PLAN")
        with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
            jump.validate_result(plan(), original._run())
        with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
            jump.validate_result(original.plan(), run())

    def test_two_real_launches_share_state_and_have_no_idle_gap(self):
        core = inject(b"""
          seen[s.level.id-1].push(action);
          if(action!==[ "S",null,"L",null ][s.cursor++])throw Error("unexpected action");
        """).replace(b"return {level", b"starts++;return {cursor:0,level")
        out = run(core, "let starts=0,seen=Array.from({length:8},()=>[]);", """
          if(starts!==16||seen.some(a=>JSON.stringify(a)!=='["S",null,"L",null,"S",null,"L",null]'))
            throw Error("not two complete sequences per level");
        """)
        jump.validate_result(plan(), out)
        self.assertEqual(out["completed"], 8)
        self.assertEqual(out["series"], [dict(level=i, settle=0, short=2, long=2, phase="LONG",
                                              end="LAND") for i in range(1, 9)])

    def test_airborne_start_must_first_settle(self):
        core = original.CORE.replace(b"ground:0", b"ground:level.id===1?0:-1")
        out = run(core)
        jump.validate_result(plan(), out)
        self.assertEqual([r["settle"] for r in out["series"]], [0] + [1]*7)
        self.assertEqual(out["completed"], 8)
        self.assertEqual(run(core.replace(b"===1", b"===2")), "JUMP_INIT")

    def test_each_interruption_is_local_and_does_not_count_as_a_pair(self):
        core = inject(b"""
          const i=s.level.id;
          if(i===2&&action==="L")return [];
          if(i===3&&action==="S")return ["spring"];
          if(i===4&&action==="L"){s.status="failed";return ["hurt"]}
          if(i===5&&s.ground===-1){s.status="won";return ["goal"]}
          if(i===6&&s.ground===-1)return [];
          if(i===7&&action==="L")s.long=true;
          if(i===7&&s.long&&action===null)return [];
          if(i===8)return [];
        """).replace(b"ground:0", b"ground:level.id===8?-1:0")
        out = run(core)
        jump.validate_result(plan(), out)
        self.assertEqual(out["completed"], 1)
        self.assertEqual([(r["phase"], r["end"], r["settle"], r["short"], r["long"])
                          for r in out["series"]], [
            ("LONG", "LAND", 0, 2, 2), ("LONG", "NO_LAUNCH", 0, 2, 1),
            ("SHORT", "SPRING", 0, 1, 0), ("LONG", "FAILED", 0, 2, 1),
            ("SHORT", "WON", 0, 2, 0), ("SHORT", "LIMIT", 0, 240, 0),
            ("LONG", "LIMIT", 0, 2, 240), ("SETTLE", "LIMIT", 240, 0, 0),
        ])

    def test_reject_inconsistent_contacts_and_non_progress(self):
        for old, new, code in [
            (b's.y=s.vy=0', b's.vy=2', "JUMP_STATE"),
            (b'["land"]', b'["spring","land"]', "JUMP_EVENT"),
            (b'["land"]', b'[]', "JUMP_EVENT"),
            (b'["land"]', b'["land","jump"]', "JUMP_EVENT"),
            (b's.ground=0;', b's.ground=-1;', "JUMP_EVENT"),
            (b'["land"]', b'["private-label"]', "JUMP_EVENT"),
            (b's.time+=dt;', b's.time=1;', "JUMP_STATE"),
            (b's.time+=dt;', b'throw Error("private");', "JUMP_STEP"),
        ]:
            with self.subTest(new=new):
                self.assertEqual(run(original.CORE.replace(old, new)), code)
        for new in [b'return [];', b's.vy=0;return ["jump"];', b's.ground=0;return ["jump"];']:
            out = run(original.CORE.replace(b'return ["jump"];', new))
            jump.validate_result(plan(), out)
            self.assertEqual(out["completed"], 0)
            self.assertTrue(all(r["end"] == "NO_LAUNCH" for r in out["series"]))

    def test_velocity_only_and_unfinished_ascent_are_not_flights(self):
        stalled = original.CORE.replace(b"s.y=s.vy=", b"s.vy=")
        self.assertEqual(run(stalled), "JUMP_STATE")
        long_stalled = original.CORE.replace(
            b's.y=s.vy=action==="S"?-1:-2;',
            b's.vy=action==="S"?-1:-2;if(action==="S")s.y=s.vy;'
        )
        self.assertEqual(run(long_stalled), "JUMP_STATE")
        no_descent = original.CORE.replace(b"s.y=s.vy=0", b"s.vy=0")
        self.assertEqual(run(no_descent), "JUMP_STATE")
        uneven = original.CORE.replace(b"s.y=s.vy=0", b"s.y=-0.5;s.vy=0")
        out = run(uneven)
        jump.validate_result(plan(), out)
        self.assertEqual(out["completed"], 8)

    def test_compare_nested_state_and_event_order_even_on_later_levels(self):
        core = inject(b"if(s.level.id===8&&++n===7)delete s.switches[0].active;")
        self.assertEqual(run(core, "let n=0;"), "JUMP_REPLAY")
        core = original.CORE.replace(b'return ["jump"];', b'''
          return s.level.id===8&&++n===4?["wall","jump"]:["jump","wall"];
        ''')
        self.assertEqual(run(core, "let n=0;"), "JUMP_REPLAY")
        core = inject(b"if(s.level.id===7)s.level.changed=1;")
        self.assertEqual(run(core), "JUMP_REPLAY")

    def test_result_is_typed_bounded_and_recomputed(self):
        out = run()
        for change in [dict(completed=7), dict(completed=True), dict(levels=8.0),
                       dict(series=out["series"][:-1]), dict(hz=1), dict(consistent=1)]:
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), dict(out, **change))
        for change in [dict(level=True), dict(level=8), dict(phase="SHORT"), dict(short=0),
                       dict(long=1), dict(short=1), dict(settle=1), dict(long=241),
                       dict(short=False), dict(end="other"), dict(x=0)]:
            bad = copy.deepcopy(out)
            bad["series"][0].update(change)
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), bad)
        for change in [dict(end="LIMIT", long=239), dict(end="NO_LAUNCH", long=2),
                       dict(phase="SETTLE", end="NO_LAUNCH", settle=1, short=0, long=0)]:
            bad = copy.deepcopy(out)
            bad["completed"] -= 1
            bad["series"][1].update(change)
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), bad)


if __name__ == "__main__":
    unittest.main()
