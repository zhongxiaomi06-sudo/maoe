"""Synthetic playfield and private evidence checks. No original art or code."""

import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_illustrated as page  # noqa: E402
import helmet_illustrations_test as fixture  # noqa: E402
import helmet_jump_test as sim  # noqa: E402
import helmet_physics_inputs_test as pins  # noqa: E402
import helmet_track_test as track  # noqa: E402

RENDER = fixture.RENDER.replace(
    "ctx.drawImage(frames.f1,0,0);",
    """if(state.status!=="playing"||height!==515||mode!=="run")throw Error("state");
    ctx.drawImage(frames.f1,50+state.x,120+state.y,50,hold?24:48);"""
)


def plan(width, height, *, cancel=False):
    def seen(name, n, change=False):
        s = dict(action="assert", selector="#"+name, textSha256=h.sha(str(n).encode()))
        if change:
            s["textTransition"] = True
        return s

    steps = [
        dict(action="wait", selector="#ready"), seen("round", 1), seen("jump", 0),
        dict(action="key", key="Space", ms=60), seen("short", 1, True), seen("jump", 1),
        dict(action="wait", selector="#landed"), seen("returned", 1),
        dict(action="click", selector="#restart"), seen("round", 2), seen("jump", 0),
        seen("long", 0),
        dict(action="drag", x=width//2, y=height//2, toX=width//2+1, toY=height//2, ms=400),
        seen("long", 1, True), seen("jump", 1), dict(action="wait", selector="#landed"),
        seen("returned", 1), dict(action="click", selector="#level8"),
        seen("level", 8), seen("round", 3), seen("jump", 0),
    ]
    if cancel:
        steps[3:3] = [
            dict(action="down", x=width//2, y=height//2),
            dict(action="wait", selector=".pressureLong"),
            seen("pressure", "长按"),
            dict(action="key", key="Escape"),
            dict(action="assert", selector="#pressure", visible=False), dict(action="up"),
            dict(action="assert", selector="#pressure", visible=False),
            seen("jump", 0), seen("long", 0), seen("short", 0),
        ]
    return dict(width=width, height=height, steps=steps, subdirectory=True)


class Setup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        linked = pins.fixture(self.store, sim.CORE + b"""
          export const HEIGHT=515;
          export function reset(){}""")
        original = track.request(linked, sim.plan())
        original["runner"]["holdMs"] = 220
        art = original["drawing"] = fixture.sample()
        art.update(source=RENDER, sha256=h.sha(RENDER.encode()))
        static = page.art.inspect(self.store, original)
        self.req = dict(original=original, sealed={k: static[k] for k in ("proof", "linked")},
                        plans=[plan(1366, 768), plan(1920, 1080)])
        self.calls = 0

    def send(self, **fields):
        def pipe(orders, online):
            self.assertEqual([], orders)
            self.calls += int(online)
            return dict(binding="b"*64, patches=[])
        return page.handoff(self.store, "test", "a"*40, dict(self.req, **fields),
                            lambda: None, pipe)


class Static(Setup):
    def test_fail_closed(self):
        with patch.object(h.browser, "observe_desktop") as browser:
            pre = self.send()
            self.assertEqual(pre["status"], "preview")
            self.assertEqual((pre["files"], pre["privateOnly"], pre["executed"]),
                             (25, True, False))
            self.assertEqual(self.calls, 0)
            for field in ("linked", "proof"):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    self.send(sealed={**self.req["sealed"], field: "0"*64}, confirm=pre["seal"])
            for s in (dict(action="click", selector="#sky"), dict(action="down", x=10, y=1),
                      dict(action="key", key="Enter"), dict(action="assert", selector="#short")):
                plans = copy.deepcopy(self.req["plans"])
                plans[0]["steps"][3] = s
                with self.subTest(s=s), self.assertRaises(ValueError):
                    self.send(plans=plans)
            browser.assert_not_called()
            self.assertFalse((self.store/"helmet/illustrations").exists())

    def test_unchanged_binding(self):
        files, digest, size = page.assemble(self.store, self.req)
        self.assertEqual(h.sha(files["maoe-core.js"]), self.req["sealed"]["linked"])
        self.assertNotIn(b"must not run", files["maoe-core.js"])
        self.assertIn(b"layer.paint(brush,state,hold!==null)", files["maoe-paint.js"])
        self.assertEqual(len(files), 25)
        self.assertEqual(h.sha(h.archive.package(files)), digest)
        self.assertGreater(size, 1000)
        original = copy.deepcopy(self.req["original"])
        original["runner"]["holdMs"] += 1
        with self.assertRaisesRegex(ValueError, "ATLAS_SEAL"):
            self.send(original=original)


class DrawingClock(unittest.TestCase):
    def run_checks(self, checks):
        # Manual 120 Hz clock with a foreground probe. No browser timing assumptions.
        rig = track.runner
        env = r"""
const listen=Target.prototype.addEventListener,nodes={play:surface};
Target.prototype.addEventListener=function(type,fn,opts){
  listen.call(this,type,fn,{signal:{aborted:false},...opts});
};
class Picture {
  naturalWidth=1;naturalHeight=1;complete=true;
  async decode(){}
}
globalThis.Image=Picture;
nodes.sky=new Picture();
document.getElementById=id=>nodes[id]??=Object.assign(new Target(),{
  textContent:"",setAttribute(){},style:{setProperty(k,v){this[k]=v}}
});
let ink=0,blank=false,openPath=false;
Object.assign(surface,{width:780,height:1030,focus(){},getContext(){return {
  save(){},restore(){},setTransform(...a){assert.deepEqual(a,[2,0,0,2,0,0])},
  clearRect(...a){assert.deepEqual(a,[0,0,390,515]);ink=0},
  beginPath(){openPath=false},
  getImageData(){return {data:new Uint8Array(256).fill(ink)}}
}}});
const draws=[];
globalThis.MAOEDrawing={
  keys:Array.from({length:21},(_,i)=>"p"+i),
  bind(m){assert.equal(Object.keys(m).length,21)},
  paint(ctx,state,held){
    assert.equal(state,starts.at(-1));
    assert.equal(ink,0);assert.equal(openPath,false);
    openPath=true;
    if(!blank)ink=255;
    draws.push([state.top,state.ground,held]);
  }
};
"""
        script = page.runner.script(rig.PLAN, 220, illustrated=True).decode()
        script += page.PAGE.replace("__SIZES__", "Array(22).fill([1,1])")
        checks = checks.replace("__SPRING__", repr(rig.PLAN["spring"]))
        subprocess.run([rig.NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
                       input=(rig.NODES + env + script + checks).encode(), cwd=rig.TOOLS.parent,
                       timeout=18, check=True, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})

    def test_live_hold_spring_and_new_round(self):
        self.run_checks(r"""
setImmediate(()=>{
  const latest=()=>draws.at(-1);
  assert.equal(nodes.ready.hidden,false);
  assert.deepEqual(latest(),[3,0,false]);
  assert.equal(nodes.pressure.hidden,true);
  mouse("down");at(219);assert.deepEqual(latest(),[3,0,true]);
  assert.equal(nodes.pressure.hidden,false);
  assert.equal(nodes.pressure.textContent,"短按");
  assert.equal(nodes.pressure.className,"");
  assert.equal(Number(nodes.pressure.style["--fill"])<1,true);
  at(220);assert.equal(nodes.pressure.textContent,"长按");
  assert.equal(nodes.pressure.className,"pressureLong");
  assert.equal(Number(nodes.pressure.style["--fill"]),1);
  at(400);assert.deepEqual(latest(),[3,0,true]);
  mouse("up");at(409);assert.deepEqual(latest(),[1,-1,false]);
  assert.equal(nodes.pressure.hidden,true);
  assert.equal(nodes.long.textContent,"1");
  at(418);assert.equal(nodes.landed.hidden,false);assert.equal(nodes.returned.textContent,"1");
  fault=s=>{s.ground=-1;s.vy=-1;s.top=2;return [__SPRING__]};
  at(427);assert.equal(nodes.landed.hidden,true);assert.equal(nodes.phase.textContent,"弹簧起跳");
  fault=null;at(435);assert.equal(nodes.landed.hidden,false);
  assert.equal(nodes.returned.textContent,"2");
  nodes.restart.fire("click");assert.equal(nodes.returned.textContent,"0");
  assert.equal(nodes.landed.hidden,true);assert.equal(nodes.round.textContent,"2");
  nodes.level8.fire("click");assert.equal(nodes.phase.textContent,"空中");
  at(444);assert.equal(nodes.phase.textContent,"准备起跳");
  assert.equal(nodes.returned.textContent,"0");assert.equal(nodes.landed.hidden,true);
  mouse("down");at(470);
  key("down",{code:"Escape"});mouse("up");at(700);
  assert.equal(nodes.pressure.hidden,true);assert.equal(nodes.jump.textContent,"0");
  key("down");at(930);assert.equal(nodes.pressure.textContent,"长按");
  window.fire("blur");assert.equal(nodes.pressure.hidden,true);
  key("up");window.fire("focus");at(950);
  assert.equal(nodes.jump.textContent,"0");
  key("down",{target:surface});surface.fire("blur");
  key("up",{target:surface});at(970);
  assert.equal(nodes.pressure.hidden,true);assert.equal(nodes.jump.textContent,"0");
  key("down");document.fire("focusin",{target:nodes.restart});
  key("up");at(990);
  assert.equal(nodes.pressure.hidden,true);assert.equal(nodes.jump.textContent,"0");
  mouse("down");at(1010);assert.equal(nodes.pressure.hidden,false);
  surface.fire("lostpointercapture",{pointerId:7,pointerType:"mouse",isPrimary:true});
  assert.equal(nodes.pressure.hidden,true);
  mouse("down");at(1050);nodes.restart.fire("click");
  assert.equal(nodes.pressure.hidden,true);
  assert.equal(nodes.jump.textContent,"0");
  const see=(id,value)=>assert.equal(nodes[id].textContent,String(value));
  const win=()=>{fault=s=>{s.status="won";return ["goal"]};at(clock+10);fault=null};
  const fire=id=>nodes[id].fire("click");
  see("cleared",0);assert(nodes.next.hidden);
  fire("next");see("level",8);
  fault=s=>{s.status="failed";return ["fall"]};at(1060);fault=null;
  assert.equal(nodes.phase.className,"missed");see("phase","掉下平台");
  see("cleared",0);assert(nodes.next.hidden&&nodes.landed.hidden);
  fire("restart");see("level",8);assert.equal(nodes.phase.className,"");
  win();see("cleared",1);assert.equal(nodes.phase.className,"reached");
  assert(!nodes.next.hidden);see("next","回到第 1 关");
  nodes.next.fire("click",{isTrusted:false});see("level",8);
  fire("level8");assert(nodes.next.hidden);win();see("cleared",1);
  fire("next");see("level",1);assert(nodes.next.hidden);
  for(let i=1;i<=7;i++){
    see("level",i);see("cleared",i);
    win();see("cleared",i+1);
    if(i<7){see("next","下一关");fire("next")}
  }
  see("phase","八关通关");see("next","再玩一轮");fire("next");
  see("level",1);see("cleared",0);assert(nodes.next.hidden&&nodes.landed.hidden);
  blank=true;
  assert.throws(()=>nodes.level1.fire("click"),/ATLAS_PAINT/);
  assert.equal(nodes.ready.hidden,true);
  window.fire("pagehide");assert.equal(frames.size,0);
});
""")

    def test_release_cue_requires_same_hold_air_start_jump_landing_and_duration(self):
        self.run_checks(r"""
setImmediate(()=>{
  function cue(expected){
    const names=["jumpHint","airHold","chargeWait","releaseNow"];
    assert.deepEqual(names.filter(name=>!nodes[name].hidden),[expected]);
  }
  function launch(){
    nodes.level1.fire("click");
    key("down");clock+=60;key("up");at(clock+9);
    assert.equal(nodes.jump.textContent,"1");
    assert.equal(nodes.phase.textContent,"已起跳");
    cue("jumpHint");
  }
  launch();
  mouse("down");cue("airHold");
  at(clock+219);cue("chargeWait");
  assert.equal(nodes.landed.hidden,false);
  assert.equal(nodes.phase.textContent,"稳稳落地");
  at(clock+1);cue("releaseNow");
  mouse("up",{pointerId:8});cue("releaseNow");
  mouse("up");cue("jumpHint");at(clock+30);
  for(const [name,n] of Object.entries({jump:2,returned:2,short:1,long:1}))
    assert.equal(nodes[name].textContent,String(n));

  // The meter can be full before contact, too.
  launch();key("down");fault=()=>[];at(clock+300);
  assert.equal(nodes.pressure.className,"pressureLong");cue("airHold");
  fault=null;at(clock+10);cue("releaseNow");
  fault=s=>{s.ground=-1;return []};at(clock+10);cue("airHold");
  fault=null;at(clock+10);cue("jumpHint");
  key("up");cue("jumpHint");

  // A natural drop and a spring alone are both airborne, neither starts a jump.
  nodes.level8.fire("click");mouse("down");cue("airHold");at(clock+240);cue("jumpHint");
  mouse("cancel");nodes.level1.fire("click");
  fault=s=>{s.ground=-1;s.vy=-1;return [__SPRING__]};at(clock+10);
  fault=null;mouse("down");cue("airHold");at(clock+240);cue("jumpHint");
  mouse("cancel");
  // An ordinary ground press must not reuse a prior landing.
  launch();at(clock+15);mouse("down");at(clock+240);cue("jumpHint");
  assert.equal(nodes.pressure.className,"pressureLong");mouse("cancel");

  launch();mouse("down",{isTrusted:false});at(clock+240);cue("jumpHint");
  launch();mouse("down");cue("airHold");mouse("cancel");at(clock+240);cue("jumpHint");
  mouse("down");at(clock+230);cue("jumpHint");mouse("cancel");
  for(const stop of [()=>key("down",{code:"Escape"}),()=>mouse("cancel"),
    ()=>surface.fire("blur"),()=>window.fire("blur"),()=>nodes.restart.fire("click")]){
    launch();mouse("down");at(clock+240);cue("releaseNow");
    stop();cue("jumpHint");assert.equal(nodes.pressure.hidden,true);
    mouse("up");window.fire("focus");at(clock+250);cue("jumpHint");
    assert.equal(nodes.long.textContent,"0");
  }
  window.fire("pagehide");
});
""")


class AirHold(Setup):
    def setUp(self):
        # Give the first synthetic flight 180 ticks for real browser input.
        # The runner, its scheduling and the press threshold are unchanged.
        core = sim.CORE.replace(b"return [\"jump\"];", b"""
          s.remaining=action==="S"?180:30;
          return ["jump"];""").replace(b"s.ground=0;", b"""
          if(--s.remaining>0)return [];
          s.ground=0;""")
        with patch.object(sim, "CORE", core):
            super().setUp()

    def test_mouse_begins_during_keyboard_flight(self):
        def seen(name, value):
            return dict(action="assert", selector="#"+name, textSha256=h.sha(str(value).encode()))

        for p in self.req["plans"]:
            p["steps"] = [
                dict(action="wait", selector="#ready"), seen("round", 1),
                dict(action="key", key="Space", ms=60),
                dict(action="down", x=p["width"]//2, y=p["height"]//2),
                dict(action="wait", selector="#releaseNow"), dict(action="up"),
                dict(action="wait", selector="#landed"), seen("returned", 2), seen("jump", 2),
                seen("short", 1), seen("long", 1), seen("round", 1), seen("level", 1),
                dict(action="assert", selector="#releaseNow", visible=False),
            ]
        seal = self.send()["seal"]
        report = self.send(confirm=seal)
        self.assertEqual(report["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in report["views"]
        ])
        self.assertEqual([v["frames"] for v in report["views"]], [15, 15])
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))


class Browser(Setup):
    def test_cancel_real_hold_before_two_jumps(self):
        self.req["plans"] = [plan(p["width"], p["height"], cancel=True)
                             for p in self.req["plans"]]
        seal = self.send()["seal"]
        report = self.send(confirm=seal)
        self.assertEqual(report["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in report["views"]
        ])
        self.assertEqual([v["frames"] for v in report["views"]], [32, 32])
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
        self.assertFalse(report["accepted"])
        self.assertEqual(self.calls, 1)

    def test_image_input_restart(self):
        seal = self.send()["seal"]
        report = self.send(confirm=seal)
        self.assertEqual(report["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in report["views"]
        ])
        self.assertEqual([v["frames"] for v in report["views"]], [22, 22])
        self.assertFalse(report["accepted"])
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
        self.assertEqual(self.calls, 1)
        dest = self.store/"helmet/illustrations"/seal
        self.assertFalse((dest/"game.zip").exists())
        self.assertEqual(len(list(dest.iterdir())), 47)


if __name__ == "__main__":
    unittest.main()
