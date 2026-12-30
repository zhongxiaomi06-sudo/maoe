"""Closed thermal takeover plans, synthetic events, and a separate browser fixture."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_browser as browser  # noqa: E402
import helmet_cooling as cooling  # noqa: E402
import helmet_cooling_floor_test as floor  # noqa: E402
import helmet_cooling_plan_test as sample  # noqa: E402
import helmet_cooling_resume_test as resume  # noqa: E402
import helmet_cooling_test as clock  # noqa: E402
import helmet_stage as stage  # noqa: E402

DOWN = dict(sample.DOWN, takeover=True)
TAIL = [DOWN, sample.MOVE, sample.HOT]
STEPS = [*resume.PULL, *TAIL]
WAIT = dict(clock.GOOD, frames=9, elapsedMs=9000, downMs=9075, descending=True, twoBelow=True,
            interior=True, trusted=True, captured=True)


def receipt():
    view = resume.receipt()
    view["steps"].pop(3)
    view["steps"][3]["takeoverWait"] = WAIT.copy()
    view["surfaceFrames"].pop(4)
    view["sha256"].pop(4)
    view.update(frames=7, surface=stage.summary(view["surfaceFrames"]))
    return view


class TakeoverPlan(unittest.TestCase):
    def test_ceiling_requires_exact_relative_replay_and_two_claims(self):
        first = dict(sample.HOT, thermalTarget=68)
        final = dict(sample.HOT, thermalTarget=92, stateSha256="f"*64)
        marker = dict(DOWN, ceiling=True)
        read = floor.panel.base.reading
        steps = [read(28), sample.DOWN, sample.MOVE, first, marker, sample.MOVE, final, read(92)]
        req = resume.pair(steps)
        h.validate(req)
        for k in range(5, 8):
            self.assertTrue(stage.cooling_path(steps[:k], 4, complete=False))
            self.assertFalse(stage.cooling_path(steps[:k], 4))
        for i, patch in [
            (0, read(29)), (1, dict(x=2)), (3, dict(thermalTarget=67)),
            (4, dict(ceiling=1)), (4, dict(takeover=False)), (5, dict(x=2)),
            (6, dict(thermalTarget=91)), (6, dict(stateSha256=first["stateSha256"])),
            (7, read(68)),
        ]:
            bad = deepcopy(steps)
            bad[i] = dict(bad[i], **patch)
            with self.subTest(i=i, patch=patch), self.assertRaises(ValueError):
                h.validate(resume.pair(bad))
        for bad in [steps[1:], steps[:-1], [*steps, read(92)], [*steps[:4], DOWN, *steps[5:]]]:
            with self.assertRaises(ValueError):
                h.validate(resume.pair(bad))
        for second in [STEPS, [*steps[:6], dict(final, stateSha256="b"*64), read(92)]]:
            bad = deepcopy(req)
            bad["plans"][1]["steps"] = second
            with self.assertRaises(ValueError):
                h.validate(bad)
        proof = dict(WAIT, headroom=True)
        rows = receipt()["surfaceFrames"]
        rows.insert(1, deepcopy(rows[0]))
        rows.append(dict(deepcopy(rows[-1]), changed=False))
        stage.check_rows(rows, steps)
        for indices in ((2, 3, 4), (5,), (6, 7)):
            changed = deepcopy(rows)
            for i in indices:
                changed[i]["changed"] = False
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                stage.check_rows(changed, steps)
        self.assertTrue(cooling.valid_takeover(proof, ceiling=True))
        self.assertFalse(cooling.valid_takeover(proof))
        self.assertFalse(cooling.valid_takeover(WAIT, ceiling=True))
        self.assertFalse(cooling.valid_takeover(dict(proof, headroom=1), ceiling=True))
        for invalid in (dict(takeover=True, goal=67), {}, dict(takeover=True, goal=68.0)):
            with self.assertRaises(ValueError):
                cooling.expression(ceiling=True, **invalid)

    def verify(self, view, steps=STEPS):
        h.check_view(view, sample.plan(steps), surface=True, thermal=True)

    def test_gate_needs_bound_hot_integer_and_new_receipt(self):
        for goal in (None, True, 63, 75, 70.0, "70"):
            with self.subTest(goal=goal), self.assertRaisesRegex(ValueError, "COOLING_START"):
                cooling.expression(takeover=True, goal=goal)
        for goal in (64, 70, 74):
            self.assertIn(f"goal={goal};", cooling.expression(takeover=True, goal=goal))
        for args in (dict(floor=True, takeover=True, goal=70), dict(goal=70)):
            with self.assertRaisesRegex(ValueError, "COOLING_START"):
                cooling.expression(**args)
        view = receipt()
        del view["steps"][3]["takeoverWait"]["twoBelow"]
        with self.assertRaises(ValueError):
            self.verify(view)

    def test_closed_pair_and_optional_text(self):
        for tail in ([], [resume.CLAIM]):
            req = resume.pair([*resume.PULL, *STEPS, *tail])
            # Each desktop has its own pinned geometry.
            req["plans"][1]["steps"] = [dict(s, x=s["x"] + 5) if "x" in s else s
                                        for s in req["plans"][1]["steps"]]
            before = deepcopy(req)
            h.validate(req)
            self.assertEqual(req, before)
        for other in (sample.STEPS, [*resume.PULL, floor.FLOOR],
                      [*resume.PULL, resume.RESUME, *resume.PULL], resume.PULL):
            req = resume.pair(STEPS)
            req["plans"][1]["steps"] = deepcopy(other)
            with self.subTest(other=other), self.assertRaises(ValueError):
                h.validate(req)

    def test_reject_mixed_modes_and_unbound_input(self):
        wait = dict(action="wait", selector="#reading")
        for marker in (dict(DOWN, takeover=1), dict(DOWN, takeover=False), dict(DOWN, ms=20),
                       dict(DOWN, action="move"), dict(DOWN, x=699), dict(DOWN, floor=True)):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                h.validate(resume.pair([*resume.PULL, marker, *TAIL[1:]]))
        for bad in ([*sample.STEPS, *STEPS], [*STEPS, sample.COOL], [*STEPS, *TAIL],
                    [*STEPS, wait], [*resume.PULL, wait, *TAIL], [*resume.PULL, DOWN],
                    [*resume.PULL, DOWN, sample.HOT], [*STEPS, dict(resume.CLAIM, visible=True)],
                    [*STEPS[:-1], dict(sample.HOT, stateSha256="b"*64)],
                    [*STEPS[:-1], dict(sample.HOT, thermalTarget=71)],
                    [*resume.PULL, DOWN, dict(sample.MOVE, x=661), sample.HOT],
                    [*STEPS, dict(action="click", selector="#restart")]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                h.validate(resume.pair(bad))
        for flags in (dict(thermal=False), dict(numeric_surface=False), dict(survey=True),
                      dict(touch={}), dict(dial=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                browser.validate_plan(sample.plan(STEPS),
                                      **dict({"thermal": True, "numeric_surface": True}, **flags))

    def test_wait_binds_only_the_real_down(self):
        self.verify(receipt())
        self.assertFalse(cooling.valid(WAIT))
        self.assertTrue(cooling.valid_takeover(WAIT))
        for change in (dict(trusted=1), dict(interior=False), dict(sameRound=False),
                       dict(twoBelow=False), dict(twoBelow=1),
                       dict(descending=False), dict(captured=False), dict(frames=2),
                       dict(downMs=8999), dict(downMs=10001), dict(downMs=True),
                       dict(elapsedMs=35000, downMs=35001), dict(raw=68)):
            view = receipt()
            view["steps"][3]["takeoverWait"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify(view)
        view = receipt()
        view["steps"][4]["takeoverWait"] = view["steps"][3].pop("takeoverWait")
        with self.assertRaises(ValueError):
            self.verify(view)
        with self.assertRaises(ValueError):
            self.verify(receipt(), [*resume.PULL, *resume.PULL])
        for i, key in ((2, "readoutWait"), (5, "resumed"), (5, "readoutWait")):
            view = receipt()
            del view["steps"][i][key]
            with self.assertRaises(ValueError):
                self.verify(view)

    def test_miss_reset_and_failure_before_release(self):
        for start, patch in ((1, dict(hits=0)), (4, dict(hits=1)), (4, dict(presses=1, hits=1)),
                             (5, dict(ready=False, changed=False)),
                             (6, dict(round=2, hits=0, presses=0))):
            view = receipt()
            for row in view["surfaceFrames"][start:]:
                row.update(patch)
            view["surface"] = stage.summary(view["surfaceFrames"])
            with self.subTest(start=start, patch=patch), self.assertRaises(ValueError):
                self.verify(view)
        view = receipt()
        for key in ("steps", "surfaceFrames", "sha256"):
            view[key].pop()
        view.update(ok=False, partial=True, failedAction="up", failedStep=6,
                    failedPhase="SETTLE_READOUT", code="READOUT_TIMEOUT",
                    frames=6, actions=5, surface=stage.summary(view["surfaceFrames"]))
        self.verify(view)
        with self.assertRaises(ValueError):
            self.verify(view, STEPS[:-1])
        for stage_name in ("OBSERVE", "SNAP", "TARGET", "TEMPERATURE", "VISIBLE",
                           "STATE", "QUIET", "EVALUATE"):
            self.verify(dict(view, failedPhase="SETTLE_"+stage_name))
        for phase in ("SETTLE_OTHER", "SETTLE_45", None):
            with self.assertRaises(ValueError):
                self.verify(dict(view, failedPhase=phase))
        for code in cooling.CODES:
            self.verify(dict(ok=False, code=code))


# Synthetic browser primitives use the existing deterministic clock, with no page.
# Emulate the window capture listener BEFORE the canvas bridge's two mutations.
PROBE = r"""
let i=0;
function draw(now,target){
  clock+=1000;i++;
  data.actual=String(now);data.setpoint=String(target);data.rest=String(2+i);
  if(i===8)change("edge");
  sync();
  if(raf){const callback=raf;raf=null;callback(i)}
}
function pickup(){
  const e={type:"pointerdown",isTrusted:true,isPrimary:true,pointerType:"mouse",
    target:nodes.surface,button:0,buttons:1,clientX:3,clientY:4,pointerId:7};
  change("pre",e);
  listeners.get("pointerdown").fn(e);
  data.presses="3";data.hits="2";
  for(const key of ["presses","hits"])records.push({
    type:"attributes",target:nodes.surface,attributeName:"data-"+key
  });
  nodes.surface.hasPointerCapture=id=>id===7;
  change("post",e)
}
function drive(){
  for(let n=0;n<7;n++)draw(70,70);
  draw(68,68);
  change("fall");
  draw(67.5,67.5);
  const gate=globalThis.desktopCoolingTakeover;
  if(!gate){if(timer)timer();return false}
  change("arm");
  if(!gate("arm",3,4))return false;
  clock+=75;
  pickup();
  if(!gate("before"))return false;
  change("shot");
  const proof=gate("after");
  if(proof&&globalThis.desktopCoolingTakeover)throw Error("left armed");
  return proof
}
"""


class TakeoverWatch(unittest.TestCase):
    def test_real_press_must_retain_enough_setpoint(self):
        probe = PROBE.replace("draw(70,70)", "draw(68,68)").replace(
            "draw(68,68);\n  change", "draw(66,66);\n  change").replace(
            "draw(67.5,67.5)", "draw(65.5,65.5)")
        mock = clock.MOCK.replace("ms!==35000", "ms!==35000&&ms!==30000") + probe
        options = ['function change(at,e){if(at==="pre"){data.setpoint="'+str(value)+
                   '";sync()}}data.actual="68";data.setpoint="68";sync();'
                   for value in (52, 51.999)]
        for event in ("post", "shot"):
            options.append('function change(at,e){if(at==="'+event+'"){data.setpoint="92";'
                           'sync()}}data.actual="68";data.setpoint="68";sync();')
        run = clock.RUN.replace("pump();pending", "drive()")
        expr = cooling.expression(takeover=True, goal=68, ceiling=True)
        payload = json.dumps([expr, mock, options])
        result = subprocess.run(
            [clock.NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"], cwd=clock.HERE,
            input=("const [expr,mock,setups]=" + payload + ";\n" + run).encode(),
            timeout=10, capture_output=True, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[-500:])
        expected = [dict(WAIT, headroom=True), False, False, False]
        self.assertEqual(json.loads(result.stdout), expected)

    def test_guard_survives_the_wait_until_the_actual_press_and_png(self):
        good = ["", 'if(at==="start"){data.actual="69.5";data.setpoint="69.999";sync()}']
        cases = [*good,
            # At the sealed 70-degree target, 68.001 is still too warm even
            # when a slightly high first sample or display rounding suggests otherwise.
            'if(at==="start"){data.actual="70.5";sync()}if(at==="edge")data.actual="68.001"',
            'if(at==="start"){data.setpoint="70.002";sync()}if(at==="edge")data.setpoint="68.001"',
            'if(at==="start"){data.actual="71";sync()}',
            'if(at==="start"){data.setpoint="69";sync()}',
            'if(at==="fall")event("pointerdown")',
            'if(at==="fall")draw(70,69)', 'if(at==="fall")draw(28,28)',
            'if(at==="arm")event("wheel")', 'if(at==="arm")nodes.surface.hidden=true',
            'if(at==="pre")clock+=1001', 'if(at==="pre")e.clientX++',
            'if(at==="pre")e.isTrusted=false', 'if(at==="pre")e.pointerType="touch"',
            'if(at==="pre"){data.actual="28";data.setpoint="28";sync()}',
            'if(at==="pre"){data.actual="69";sync()}',
            'if(at==="pre"){data.rest="0";sync()}',
            'if(at==="post")data.hits="1"', 'if(at==="post")records.reverse()',
            'if(at==="post")records.push(records[0])', 'if(at==="post")event("pointercancel")',
            'if(at==="post")nodes.surface.hasPointerCapture=()=>false',
            'if(at==="shot")data.round="3"', 'if(at==="shot")event("blur")',
            'if(at==="shot")event("lostpointercapture")',
            'if(at==="shot")nodes.idle=new HTMLElement()',
        ]
        mock = clock.MOCK.replace("ms!==35000", "ms!==35000&&ms!==30000") + PROBE
        options = [f'function change(at,e){{{case}}}change("start");' for case in cases]
        run = clock.RUN.replace("pump();pending", "drive()")
        payload = json.dumps([cooling.expression(takeover=True, goal=70), mock, options])
        result = subprocess.run(
            [clock.NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"], cwd=clock.HERE,
            input=("const [expr,mock,setups]=" + payload + ";\n" + run).encode(),
            timeout=10, capture_output=True, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[-500:])
        for case, proof in zip(cases, json.loads(result.stdout), strict=True):
            with self.subTest(case=case):
                self.assertEqual(proof, WAIT if case in good else False)


class TakeoverBrowser(unittest.TestCase):
    """Independent real browser test with a synthetic continuously cooling canvas."""

    handoff = floor.panel.Panel.handoff

    def test_relative_drag_to_ceiling(self):
        floor.setup(self)
        path = self.modules / "scene.ts"
        source = path.read_bytes()
        for old, new in (
            (b"let stamp=0", b"let paused=0,startX=0,dx=0,base=28,set=28,stamp=0"),
            (b"const elapsed=performance.now()-stamp",
             b"const elapsed=(paused||performance.now())-stamp"),
            (b"69-Math.max(0,elapsed-10000-lag)/50",
             b"set-Math.max(0,elapsed-10000-lag)/500"),
            (b"return held;",
             b"if(held){paused=performance.now();base=falling(0);startX=x;dx=0}return held;"),
            (b"crossed=true;", b"crossed=true;if(held)dx=x-startX;"),
            (b"stamp=performance.now();score=advance(score,generation)",
             b"set=Math.max(28,Math.min(92,Math.round(base+80*dx/width)));"
             b"paused=0;stamp=performance.now();score=advance(score,generation)"),
        ):
            self.assertEqual(source.count(old), 1)
            source = source.replace(old, new)
        path.write_bytes(source)
        self.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
        for plan in self.req["plans"]:
            s = plan["steps"]
            s[3:] = [dict(s[3], thermalTarget=68), dict(s[1], takeover=True, ceiling=True),
                     deepcopy(s[2]),
                     dict(s[3], thermalTarget=92, stateSha256=h.sha("稳定".encode())),
                     floor.panel.base.reading(92)]
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in result["views"]
        ])
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            h.check_view(view, plan, surface=True, thermal=True)
            proof = view["steps"][4]["takeoverWait"]
            self.assertTrue(cooling.valid_takeover(proof, ceiling=True))
            for i in (3, 6):
                self.assertIs(view["steps"][i]["readoutWait"]["thermalMatched"], True)
            self.assertIs(view["steps"][6]["resumed"], True)
            self.assertIs(view["steps"][7]["textMatched"], True)
            forged = deepcopy(view)
            del forged["steps"][4]["takeoverWait"]["headroom"]
            with self.assertRaises(ValueError):
                h.check_view(forged, plan, surface=True, thermal=True)
        self.assertTrue(h.audit(self.store, "fixture", preview["seal"])["verified"])

    def test_mid_descent_takeover(self):
        floor.setup(self)
        path = self.modules / "scene.ts"
        source = path.read_bytes()
        for before, after in (
            (b"let stamp=0", b"let paused=0,stamp=0"),
            (b"const elapsed=performance.now()-stamp",
             b"const elapsed=(paused||performance.now())-stamp"),
            (b"return held;", b"if(held)paused=performance.now();return held;"),
            (b"stamp=performance.now();score=advance(score,generation)",
             b"paused=0;stamp=performance.now();score=advance(0,generation)"),
        ):
            self.assertEqual(source.count(before), 1)
            source = source.replace(before, after)
        path.write_bytes(source)
        self.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
        for plan in self.req["plans"]:
            steps = plan["steps"]
            steps[4:] = [dict(steps[1], takeover=True), *deepcopy(steps[2:4]),
                         floor.panel.base.reading(69)]
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep")) for v in result["views"]
        ])
        self.assertEqual(len(result["views"]), 2)
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            h.check_view(view, plan, surface=True, thermal=True)
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (9, 6, 2))
            rows = view["surfaceFrames"]
            self.assertTrue(all(r["round"] == 1 and r["pixels"]["nonUniform"] for r in rows))
            for field in ("presses", "hits"):
                self.assertEqual([r[field] for r in rows], [0, 0, 1, 1, 1, 2, 2, 2, 2])
            self.assertTrue(cooling.valid_takeover(view["steps"][4]["takeoverWait"]))
            self.assertIs(view["steps"][6]["resumed"], True)
            self.assertIs(view["steps"][7]["textMatched"], True)
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])


if __name__ == "__main__":
    unittest.main()
