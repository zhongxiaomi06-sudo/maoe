"""Synthetic DOM and scene protocol only. No browser, downloads or real scene."""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import helmet_touch as touch  # noqa: E402
import helmet_workbench as bench  # noqa: E402
import helmet_workshop_test as fixture  # noqa: E402


class Workbench(unittest.TestCase):
    def test_only_complete_validated_protocol_and_static_dependencies(self):
        options = fixture.fixture()
        old = copy.deepcopy(options)
        control = {k: v for k, v in options.items() if k != "workshop"}
        script = touch.script(control)
        js = bench.adapter(options)
        self.assertEqual(old, options)
        self.assertEqual(script, touch.script(control))
        self.assertEqual(js, bench.adapter(dict(reversed(list(options.items())))))
        self.assertNotRegex(js.decode(), r"https?://|\b(fetch|import|eval)\s*\(|\.innerHTML\b")
        with self.assertRaises(ValueError):
            bench.adapter(control)
        for key in ["transition", "workshop", "entry", "dispose", "guide"]:
            broken = copy.deepcopy(options)
            broken[key] = "x();"
            with self.subTest(key=key), self.assertRaises(ValueError):
                bench.adapter(broken)
        for key in ["pour", "drain", "pack", "next"]:
            broken = copy.deepcopy(options)
            del broken["transition"][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                bench.adapter(broken)

    def run_js(self, checks, prepare=""):
        # The synthetic data module is trusted test code. Use the same realm for
        # all scene functions to exercise the direct synchronous binding checks.
        core = fixture.CORE.decode().replace("export function", "function")
        js = bench.adapter(fixture.fixture()).decode()
        body = "\n".join([core, MOCK, prepare, js, checks])
        source = (
            'const vm=require("node:vm"),assert=require("node:assert/strict");\n'
            'vm.runInNewContext(' + json.dumps(body) + ',{assert,AbortController},'
            '{timeout:2000,contextCodeGeneration:{strings:false,wasm:false}});'
        )
        proc = subprocess.run(
            [fixture.NODE, "--input-type=commonjs", "-"], cwd=HERE, input=source.encode(),
            env={"HOME": "/dev/null", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
            timeout=10, capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode()[-1600:])

    def test_real_handler_order_through_three_timers_award_and_again(self):
        self.run_js(r"""
fresh();
tap("unknown");assert.ok(nodes.feedback.textContent);assert.equal(data().accepted,"0");
wash();assert.equal(data().pending,"1");assert.equal(active.state.crop.grade,"fresh");
advanceClock(2499);assert.equal(active.state.crop.grade,"fresh");
advanceClock(1);assert.equal(active.state.crop.grade,"rinsed");assert.equal(data().pending,"0");
send("pear","cuttingboard");tap("paringknife");assert.equal(active.state.crop.grade,"diced");
send("pear","cookpot");send("cookpot","fryer");assert.equal(data().pending,"1");
advanceClock(1999);assert.equal(active.state.potState,"heating");
advanceClock(1);assert.equal(active.state.potState,"cooked");
send("cookpot","coolrack");tap("portal");tap("passage");tap("fetchcarton");
send("carton","tray");tap("exitgate");send("carton","coolrack");
send("cookpot","carton");assert.equal(data().pending,"1");
advanceClock(1099);assert.ok(nodes.result.hidden);assert.equal(data().done,"0");
advanceClock(1);
assert.deepEqual(active.animations,["paringknife","cookpot:carton"]);
assert.equal(data().pending,"0");assert.equal(data().done,"1");
assert.equal(active.state.wearing,"hat");assert.deepEqual(active.state.prizes,["hat"]);
assert.equal(nodes.result.hidden,false);assert.equal(document.focused,nodes.again);
const old=active,attempts=data().presses;
tap("portal");assert.equal(data().presses,attempts);
assert.equal(data().drops,"9");
nodes.again.fire("click");fresh(2);assert.equal(old.disposed,1);
assert.deepEqual(active.state.prizes,[]);
window.fire("pagehide");assert.equal(active.disposed,1);assert.equal(frames.size,0);
assert.deepEqual(errors,[]);
""")

    def test_alternate_inputs_and_pending_completion_preserve_another_room(self):
        self.run_js(r"""
fresh();tap("portal");tap("archway");tap("pluck");
tap("exitgate");assert.equal(active.state.place,"garden");assert.ok(nodes.feedback.textContent);
tap("pear");tap("tray");assert.equal(active.state.crop.spot,"basket");
assert.equal(data().selected,"0");assert.equal(data().drops,"0");tap("exitgate");
press("pear");nodes.surface.fire("pointermove",point("sink",1));
nodes.surface.fire("pointerup",point("sink",0));
assert.equal(data().drops,"1");assert.equal(data().pending,"1");
tap("portal");tap("passage");tap("fetchcarton");
assert.equal(active.state.place,"store");assert.ok(active.state.carton.present);
advanceClock(2500);assert.equal(data().pending,"0");assert.ok(active.state.carton.present);
assert.equal(active.state.crop.grade,"rinsed");assert.equal(active.state.place,"store");
assert.equal(nodes.guide.textContent,"Visit store");assert.deepEqual(errors,[]);
""")

    def test_pending_free_play_then_restart_isolates_old_events_and_timers(self):
        self.run_js(r"""
fresh();wash();tap("portal");assert.equal(active.state.place,"loft");
assert.equal(data().pending,"1");
const old=active, [late]=timers.values(), lost=[...frames.values()];
press("archway");nodes.restart.fire("click");fresh(2);
assert.equal(old.disposed,1);assert.equal(old.cancelled,1);assert.equal(old.node.capture,null);
assert.equal(timers.size,0);advanceClock(5000);late.fn();old.hooks.pick("portal");old.hooks.ready();
for(const frame of lost)frame(clock);
old.node.fire("pointerup",point("archway",0));fresh(2);
tap("portal");assert.equal(active.state.place,"loft");
assert.equal(nodes.guide.textContent,"Visit loft");assert.equal(data().hits,"1");
window.fire("pagehide");nodes.restart.fire("click");
assert.equal(active.disposed,1);assert.equal(frames.size,0);assert.deepEqual(errors,[]);
""")

    def test_blur_lost_capture_escape_geometry_and_non_primary_pointers(self):
        self.run_js(r"""
fresh();
const c=active.node;
c.fire("pointerdown",{...point("portal",1),isTrusted:false});
c.fire("pointerdown",{...point("portal",1),isPrimary:false});
c.fire("pointerdown",{...point("portal",1),button:2,buttons:2});
assert.equal(data().presses,"0");
for(const abort of [
  ()=>window.fire("blur"),()=>window.fire("resize"),()=>c.fire("pointercancel",point("portal",0)),
  ()=>{c.capture=null;c.fire("lostpointercapture",point("portal",0))},
  ()=>window.fire("keydown",{key:"Escape"}),
  ()=>{document.hidden=true;document.fire("visibilitychange");document.hidden=false},
  ()=>{box.left++;tick()},()=>{box.width++;c.fire("pointerup",point("portal",0))},
  ()=>c.fire("pointermove",point("portal",0))
]){
  press("portal");assert.equal(c.capture,7);
  c.fire("pointerup",{...point("portal",0),pointerId:8});assert.equal(c.capture,7);
  abort();assert.equal(c.capture,null);
  c.fire("pointerup",point("portal",0));assert.equal(data().hits,"0");
}
assert.equal(data().cancels,"9");assert.equal(active.cancelled,9);
assert.equal(active.state.place,"atrium");tap("portal");tap("archway");tap("pluck");tap("pear");
assert.equal(data().selected,"1");press("pear");c.fire("pointermove",point("tray",1));
window.fire("keydown",{key:"Escape"});assert.equal(data().selected,"0");
assert.equal(active.state.crop.spot,"branch");assert.equal(data().drops,"0");
assert.deepEqual(errors,[]);
""")

    def test_mismatched_hit_and_unknown_marker_do_not_change_selection_or_end_round(self):
        self.run_js(r"""
fresh();
const c=active.node,{pick,drop}=active.hooks;
press("portal");c.fire("pointermove",point("portal",1));c.fire("pointerup",point("portal",0));
assert.equal(data().hits,"0");assert.ok(nodes.feedback.textContent);
active.hooks.drop=()=>pick("portal");
press("portal");c.fire("pointermove",point("archway",1));c.fire("pointerup",point("archway",0));
assert.equal(data().hits,"0");assert.equal(active.state.place,"atrium");
active.hooks.drop=drop;
tap("portal");tap("archway");tap("pluck");tap("pear");
assert.equal(active.selected,"pear");
tap("unknown");
active.hooks.pick=()=>pick(123);
tap("tray");
active.hooks.pick=pick;
press("pear");c.fire("pointermove",point("unknown",1));c.fire("pointerup",point("unknown",0));
assert.equal(data().hits,"4");assert.equal(data().accepted,"4");assert.equal(data().drops,"0");
assert.equal(active.selected,"pear");assert.equal(active.state.crop.spot,"branch");
tap("tray");assert.equal(active.state.crop.spot,"basket");assert.equal(data().round,"1");
assert.equal(nodes.feedback.textContent,"");assert.deepEqual(errors,[]);
""")

    def test_distant_release_without_real_move_cancels_instead_of_selecting(self):
        self.run_js(r"""
fresh();
const c=active.node;
press("portal");c.fire("pointerup",point("archway",0));
press("portal");c.fire("pointermove",point("portal",1));c.fire("pointerup",point("archway",0));
assert.equal(active.cancelled,2);assert.equal(data().cancels,"2");assert.equal(data().hits,"0");
assert.equal(active.state.place,"atrium");assert.equal(c.capture,null);
tap("portal");assert.equal(active.state.place,"loft");assert.deepEqual(errors,[]);
""")

    def test_cached_page_cancels_drag_preserves_progress_and_can_replay(self):
        self.run_js(r"""
fresh();wash();press("portal");
const old=active;
window.fire("pagehide",{persisted:true});
assert.equal(old.cancelled,1);assert.equal(old.node.capture,null);assert.equal(old.disposed,0);
assert.equal(data().pending,"1");assert.equal(timers.size,1);
window.fire("pageshow",{persisted:true});old.node.fire("pointerup",point("portal",0));
advanceClock(2500);assert.equal(old.state.crop.grade,"rinsed");
assert.equal(old.state.place,"atrium");tap("portal");assert.equal(old.state.place,"loft");
nodes.restart.fire("click");fresh(2);assert.equal(old.disposed,1);
tap("portal");assert.equal(active.state.place,"loft");
window.fire("pagehide",{persisted:false});assert.equal(active.disposed,1);
assert.equal(frames.size,0);assert.deepEqual(errors,[]);
""")

    def test_late_ready_restart_and_stale_scene_callbacks(self):
        self.run_js(r"""
const old=active;
tap("portal");assert.equal(data().presses,"0");assert.equal(data().ready,"0");
nodes.restart.fire("click");old.hooks.ready();assert.equal(data().ready,"0");
active.hooks.ready();fresh(2);
active.hooks.pick("portal");old.hooks.pick("portal");assert.equal(data().hits,"0");
tap("portal");assert.equal(data().hits,"1");assert.equal(active.state.place,"loft");
assert.equal(timers.size,0);assert.deepEqual(errors,[]);
""", "lateReady=true;")

    def test_context_loss_bad_handle_or_ambiguous_hit_stops_once(self):
        for before, event in [
            ("", 'active.node.fire("webglcontextlost")'),
            ("change=h=>{delete h.forward}", ""),
            ("change=h=>Object.defineProperty(h,'forward',{get(){accesses++}})", ""),
            ("doublePick=true", 'tap("portal")'),
            ("doublePick=true", 'tap("unknown")'),
            ("lateReady=true", "advanceClock(5000)"),
        ]:
            with self.subTest(before=before):
                self.run_js(event + r""";
assert.equal(errors.length,1);assert.match(errors[0],/^MAOE_STAGE_[A-Z_]+$/);
assert.equal(accesses,0);assert.equal(active.disposed,1);assert.equal(frames.size,0);
assert.equal(data().ready,"0");assert.ok(nodes.result.hidden);assert.ok(nodes.feedback.textContent);
nodes.restart.fire("click");assert.equal(data().round,"1");assert.equal(active.disposed,1);
""", before)

# Simulate only the original host boundary. The scene derives hits from the
# coordinates it actually receives, independently of the controller's state.
MOCK = r"""
const errors=[],console={error:s=>errors.push(s)};
let clock=0,id=0,active,lateReady=false,doublePick=false,change=()=>{},accesses=0;
const frames=new Map(),timers=new Map(),performance={now:()=>clock};
function setTimeout(fn,ms){timers.set(++id,{fn,due:clock+ms});return id}
function clearTimeout(i){timers.delete(i)}
function advanceClock(ms){
  clock+=ms;
  for(const [i,t] of [...timers])if(t.due<=clock&&timers.delete(i))t.fn()
}
function tick(){const batch=[...frames.values()];frames.clear();for(const fn of batch)fn(clock)}
const box={left:64,top:24,width:960,height:540};
const devicePixelRatio=2,innerWidth=1088,innerHeight=588;
class HTMLElement {
  constructor(){this.dataset={};this.hidden=false;this.listeners=new Map();this.isConnected=true}
  addEventListener(name,fn,{signal}={}){
    this.listeners.set(name,e=>{if(!signal?.aborted)fn(e)})
  }
  fire(name,event={}){this.listeners.get(name)?.({isTrusted:true,...event})}
  focus(){document.focused=this}
}
class HTMLButtonElement extends HTMLElement {}
class HTMLCanvasElement extends HTMLElement {
  capture=null;
  getBoundingClientRect(){return {...box}}
  replaceWith(c){this.parentElement=null;nodes.surface=c;c.parentElement=nodes.viewport}
  setPointerCapture(i){assert.equal(this.capture,null);this.capture=i}
  hasPointerCapture(i){return this.capture===i}
  releasePointerCapture(i){assert.equal(i,this.capture);this.capture=null}
}
const window=new HTMLElement(),document=new HTMLElement();
window.requestAnimationFrame=fn=>{frames.set(++id,fn);return id};
window.cancelAnimationFrame=i=>frames.delete(i);
const nodes={surface:new HTMLCanvasElement(),viewport:new HTMLElement(),guide:new HTMLElement(),
  feedback:new HTMLElement(),result:new HTMLElement(),restart:new HTMLButtonElement(),
  again:new HTMLButtonElement()};
nodes.surface.parentElement=nodes.viewport;
document.getElementById=k=>nodes[k];
document.createElement=k=>{assert.equal(k,"canvas");return new HTMLCanvasElement()};
document.readyState="complete";
const targets=["portal","archway","pluck","pear","tray","exitgate","sink","cuttingboard",
  "paringknife","cookpot","fryer","coolrack","passage","fetchcarton","carton","unknown"];
function point(name,buttons){
  assert.ok(targets.includes(name));
  return {pointerType:"mouse",button:0,isPrimary:true,buttons,pointerId:7,
          clientX:box.left+20+targets.indexOf(name)*42,clientY:box.top+80}
}
const data=()=>nodes.surface.dataset;
function press(name){nodes.surface.fire("pointerdown",point(name,1))}
function tap(name){press(name);nodes.surface.fire("pointerup",point(name,0))}
function send(a,b){
  tap(a);press(a);nodes.surface.fire("pointermove",point(b,1));
  nodes.surface.fire("pointerup",point(b,0));assert.deepEqual(errors,[])
}
function wash(){
  tap("portal");tap("archway");tap("pluck");send("pear","tray");
  tap("exitgate");send("pear","sink")
}
function fresh(round=1){
  assert.deepEqual(errors,[]);
  assert.equal(data().ready,"1");assert.equal(data().round,String(round));
  for(const key of ["hits","selected","pending","done","presses","drops","accepted"])
    assert.equal(data()[key],"0",key);
  assert.equal(nodes.guide.textContent,"Visit atrium");
  assert.equal(active.state.place,"atrium");assert.ok(nodes.result.hidden)
}
globalThis.MAOECore={initial,hint,combine,advance};
globalThis.MAOEScene={mount(env,{node,...bounds},state,guide,hooks){
  assert.deepEqual(bounds,box);assert.equal(node.width,1280);assert.equal(node.height,720);
  assert.equal(env.getWindowInfo().pixelRatio,2);assert.deepEqual(guide,hint(state));
  const ctx=active={node,state,hooks,cancelled:0,disposed:0,animations:[]};
  let start=null,moved=false;
  node.requestAnimationFrame(()=>{assert.equal(ctx.disposed,0)});
  const handle={
    dispose(){assert.equal(this,handle);assert.equal(start,null);ctx.disposed++},
    refresh(s,h){assert.equal(ctx.disposed,0);assert.deepEqual(h,hint(s));ctx.state=s},
    choose(id){ctx.selected=id},
    playCut(cmd){ctx.animations.push(cmd)},
    forward(type,{touches,changedTouches}){
      assert.equal(this,handle);assert.equal(ctx.disposed,0);assert.equal(changedTouches.length,1);
      const t=changedTouches[0];
      assert.equal(t.identifier,7);
      assert.deepEqual(touches,["touchstart","touchmove"].includes(type)?[t]:[]);
      if(type==="touchcancel"){
        start=null;ctx.cancelled++;hooks.pick("portal");return
      }
      const target=targets[(t.clientX-box.left-20)/42];assert.ok(target);
      assert.equal(t.clientY,box.top+80);
      if(type==="touchstart"){
        let rect;
        env.createSelectorQuery().select("#surface").fields({rect:true}).exec(r=>rect=r);
        assert.deepEqual(rect,[box]);
        assert.equal(start,null);start=target;moved=false;
      }else if(type==="touchmove")moved=true;
      else{
        assert.equal(type,"touchend");assert.ok(start);
        const from=start;start=null;
        if(moved)hooks.drop(from,target);
        else{hooks.pick(target);if(doublePick)hooks.pick(target)}
      }
    }
  };
  change(handle);
  if(!lateReady)hooks.ready();
  return handle
}};
"""


if __name__ == "__main__":
    unittest.main()
