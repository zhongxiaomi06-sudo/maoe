"""Synthetic input only. Run the bounded calculation directly in a local Node process."""

import copy
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_jump as jump  # noqa: E402


def plan():
    names = ("init step levels id ground x y vx vy time status action short long "
             "playing failed won jump land spring wall hurt fall goal").split()
    return {**{s: s for s in names}, "short": "S", "long": "L"}


SCENE = b"""
export const levels=[{id:1},{id:2},{id:3},{id:4},{id:5},{id:6},{id:7},{id:8}];
"""

CORE = b"""
export function init(level){
  return {level,ground:0,x:0,y:0,vx:0,vy:0,time:0,status:"playing",switches:[{active:undefined}]};
}
export function step(s,{action},dt){
  if(dt!==1/120)throw Error("unexpected dt");
  s.time+=dt;
  if(action!==null){
    if(s.ground===-1)throw Error("repeated action");
    s.ground=-1;
    s.y=s.vy=action==="S"?-1:-2;
    return ["jump"];
  }
  if(s.ground===-1){
    s.ground=0;
    s.y=s.vy=0;
    return ["land"];
  }
  return [];
}
"""


def _run(core=CORE, scene=SCENE, config=None, extra="", assertion=""):
    config = plan() if config is None else config
    code = (
        core.decode().replace("export ", "") + scene.decode().replace("export ", "") + """
        globalThis.MAOECore={get init(){return init},get step(){return step}};
        globalThis.MAOEScene={get levels(){return levels}};
        """ + extra + "\nconst run=" + jump.RUNNER + ";\ntry{\n"
        + "const value=run(" + json.dumps(config) + ");\n" + assertion +
        "\nconsole.log(JSON.stringify(value))}catch(err){console.log(JSON.stringify(err.message))}"
    )
    proc = subprocess.run(
        [shutil.which("node"), "--input-type=commonjs", "--max-old-space-size=128", "-"],
        input=code, text=True, capture_output=True, timeout=8, check=True,
        env={"HOME": "/dev/null", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
    )
    return json.loads(proc.stdout)


class Jump(unittest.TestCase):
    def test_replay_bounds_and_receipt(self):
        core = (CORE.replace(b"return {level", b"++started;return {level")
                .replace(b"s.time+=dt;", b"++steps;s.time+=dt;"))
        outcome = _run(core, extra="let started=0,steps=0;",
                       assertion='if(started!==22||steps!==488)throw Error("wrong call count")')
        jump.validate_result(plan(), outcome)
        self.assertEqual((outcome["levels"], outcome["grounded"]), (8, 8))
        self.assertEqual([(r["frames"], r["end"], r["launched"]) for r in outcome["series"]],
                         [(240, "LIMIT", False), (2, "LAND", True), (2, "LAND", True)])
        text = json.dumps(outcome)
        self.assertLessEqual(len(text.encode()), 2500)
        self.assertNotIn("switches", text)
        self.assertNotIn("playing", text)

    def test_mappings(self):
        p = plan()
        p.pop("x")
        for bad in [p, None, [], dict(plan(), file="x"), dict(plan(), x=[]),
                    dict(plan(), y="x"), dict(plan(), action="__proto__"),
                    dict(plan(), init="constructor"), dict(plan(), long="S"),
                    dict(plan(), init="x.y"), dict(plan(), short="!"),
                    dict(plan(), hurt="injury\n"), dict(plan(), failed="won"),
                    dict(plan(), spring="land"), dict(plan(), status="a"*65)]:
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                    jump.validate(bad)
        self.assertEqual(_run(config=dict(plan(), long="S")), "JUMP_PLAN")
        alt = dict(plan(), jump="go-up", playing="in-play", levels="id", action="x")
        alt_core = CORE.replace(b"jump", b"go-up").replace(b"playing", b"in-play")
        alt_core = alt_core.replace(b"{action}", b"{x:action}")
        jump.validate_result(alt, _run(alt_core, config=alt, extra="MAOEScene={id:levels};"))

    def test_mixed_ground_and_explicit_initialization(self):
        mixed = CORE.replace(b"ground:0", b"ground:level.id===1?0:-1")
        result = _run(mixed)
        jump.validate_result(plan(), result)
        self.assertEqual(result["grounded"], 1)
        for field, change in [(b"ground:0", b"ground:-1"),
                              (b"ground:0", b"ground:level.id===8?-2:0"),
                              (b"time:0", b"time:level.id===8?1:0"), (b"vx:0", b"vx:1")]:
            with self.subTest(change=change):
                core = CORE.replace(field, change)
                self.assertEqual(_run(core), "JUMP_INIT")
        self.assertEqual(_run(extra="MAOECore.init;delete MAOECore.step;"), "JUMP_BINDING")
        self.assertEqual(_run(extra="levels.reverse()"), "JUMP_LEVEL")
        self.assertEqual(_run(extra="levels[6]=levels[7]"), "JUMP_LEVEL")
        self.assertEqual(_run(extra="levels.pop()"), "JUMP_LEVEL")
        same = "const s=init(levels[0]);MAOECore={init:()=>s,step}"
        self.assertEqual(_run(extra=same), "JUMP_INIT")

    def test_spring_contact_and_terminals(self):
        core = CORE.replace(b'return ["jump"];', b'return ["wall","jump","wall"];')
        core = core.replace(b"if(s.ground===-1){", b'''if(s.ground===-1&&!s.bounced){
          s.bounced=true;return ["spring"]
        }if(s.ground===-1){''')
        out = _run(core)
        jump.validate_result(plan(), out)
        self.assertEqual([(r["frames"], r["walls"], r["springs"]) for r in out["series"]],
                         [(240, 0, 0), (3, 1, 1), (3, 1, 1)])
        self.assertEqual(_run(core.replace(b'["spring"]', b'["land","spring"]')), "JUMP_EVENT")
        core = CORE.replace(b'return ["land"];', b's.status="won";return ["goal"];')
        core = core.replace(b"return [];", b's.status="failed";return ["fall","hurt"];')
        out = _run(core)
        jump.validate_result(plan(), out)
        self.assertEqual([(r["end"], r["goals"], r["falls"], r["hurt"]) for r in out["series"]],
                         [("FAILED", 0, 1, 1), ("WON", 1, 0, 0), ("WON", 1, 0, 0)])

    def test_landing_requires_event_and_zero_vertical_speed(self):
        for event, code in [(b'[]', "JUMP_EVENT"), (b'["land","spring"]', "JUMP_EVENT")]:
            self.assertEqual(_run(CORE.replace(b'["land"]', event)), code)
        self.assertEqual(_run(CORE.replace(b"s.y=s.vy=0", b"s.y=s.vy=1")), "JUMP_STATE")
        airborne = CORE.replace(b"if(s.ground===-1){", b"if(false){")
        out = _run(airborne)
        jump.validate_result(plan(), out)
        self.assertTrue(all((r["frames"], r["end"]) == (240, "LIMIT") for r in out["series"]))

    def test_time_advances_while_playing(self):
        for clock in (b"s.time=0", b"s.time=dt", b"s.time=s.time===0?2:1"):
            with self.subTest(clock=clock):
                self.assertEqual(_run(CORE.replace(b"s.time+=dt", clock)), "JUMP_STATE")
        terminal = CORE.replace(b"s.time+=dt", b"if(action!==null)s.time+=dt")
        terminal = terminal.replace(b'return ["land"];', b's.status="failed";return ["fall"];')
        terminal = terminal.replace(b"return [];", b's.status="failed";return ["fall"];')
        out = _run(terminal)
        jump.validate_result(plan(), out)
        self.assertTrue(all(r["end"] == "FAILED" for r in out["series"]))

    def test_bad_calls_are_anonymous(self):
        for replacement, code in [
            (b'throw Error("private")', "JUMP_STEP"),
            (b'return ["not-allowed"]', "JUMP_EVENT"),
            (b"return new Array(2)", "JUMP_EVENT"),
            (b"return []", "JUMP_LAUNCH"),
            (b's.vy=0;return ["jump"]', "JUMP_LAUNCH"),
            (b's.ground=0;return ["jump"]', "JUMP_LAUNCH"),
            (b's.y=NaN;return ["jump"]', "JUMP_STATE"),
            (b'Object.defineProperty(s,"x",{get(){throw Error("private")}});return ["jump"]',
             "JUMP_STATE"),
        ]:
            with self.subTest(code=code, change=replacement):
                self.assertEqual(_run(CORE.replace(b'return ["jump"];', replacement)), code)

    def test_replay_covers_nested_data_and_event_order(self):
        for change in [b"if(++n===73)delete s.switches[0].active;return [];",
                       b'if(++n===73)return ["wall","hurt"];return ["hurt","wall"];',
                       b"if(++n===73)s.y=-0;return [];"]:
            out = _run(CORE.replace(b"return [];", change), extra="let n=0;")
            self.assertEqual(out, "JUMP_REPLAY")

    def test_reject_malformed_receipts(self):
        result = _run()
        for change in [dict(grounded=False), dict(grounded=0), dict(grounded=9), dict(levels=8.0),
                       dict(consistent=1), dict(replays=True), dict(extra=1), dict(series=[])]:
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), dict(result, **change))
        for change in [dict(mode="LONG"), dict(frames=True), dict(frames=0), dict(frames=241),
                       dict(frames=1), dict(launched=1), dict(end="LIMIT"), dict(end="OTHER"),
                       dict(hurt=True), dict(springs=2), dict(falls=3), dict(goal=1), dict(x=0)]:
            obj = copy.deepcopy(result)
            obj["series"][1].update(change)
            with self.assertRaisesRegex(ValueError, "^JUMP_RESULT$"):
                jump.validate_result(plan(), obj)


if __name__ == "__main__":
    unittest.main()
