"""A manual frame clock and synthetic input nodes. No browser or original game."""

import subprocess
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import helmet_jump_test as jump  # noqa: E402
import helmet_runner as runner  # noqa: E402

NODE = TOOLS.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
PLAN = dict(jump.plan(), x="left", y="top", action="choice", jump="rise", hurt="ouch")

NODES = r"""
"use strict";
const assert=require("node:assert/strict");
let clock=0,id=0;
const frames=new Map(),performance={now:()=>clock};
class Target{
  events=[];capture=null;
  addEventListener(type,fn,{signal}){this.events.push({type,fn,signal})}
  active(){return this.events.filter(r=>!r.signal.aborted)}
  fire(type,args={}){
    const e={target:this,isTrusted:true,timeStamp:clock,preventDefault(){this.prevented=true},
             ...args};
    for(const r of this.active())if(r.type===type)r.fn(e);
    return !!e.prevented;
  }
  setPointerCapture(n){assert.equal(this.capture,null);this.capture=n}
  hasPointerCapture(n){return this.capture===n}
  releasePointerCapture(n){assert.equal(n,this.capture);this.capture=null}
}
const window=new Target(),surface=new Target(),document=new Target();
document.body={};document.documentElement={};document.hidden=false;document.hasFocus=()=>true;
window.requestAnimationFrame=fn=>{frames.set(++id,fn);return id};
window.cancelAnimationFrame=i=>frames.delete(i);
function at(t){
  clock=t;
  const batch=[...frames.values()];frames.clear();
  for(const fn of batch)fn(clock);
}
function mouse(name,args={}){
  return surface.fire("pointer"+name,{pointerType:"mouse",pointerId:7,isPrimary:true,
    button:0,buttons:name==="down"?1:0,...args});
}
function key(name,args={}){
  return window.fire("key"+name,{code:"Space",target:document.body,...args});
}
const levels=Array.from({length:8},(_,i)=>({id:i+1,secret:"private"}));
const starts=[],inputs=[],views=[];
let fault=null,change=()=>{};
function init(level){
  const s={level,ground:level.id===8?-1:0,left:2,top:3,vx:0,vy:0,time:0,status:"playing"};
  change(s);starts.push(s);return s;
}
function step(s,{choice},dt){
  assert.equal(dt,1/120);assert.equal(s.status,"playing");
  inputs.push(choice);s.time+=dt;
  if(fault)return fault(s);
  if(s.ground===-1){s.ground=0;s.top=3;s.vy=0;return ["land"]}
  if(choice===null)return [];
  assert(["S","L"].includes(choice));
  s.ground=-1;s.vy=choice==="L"?-2:-1;s.top+=s.vy;
  return ["rise"];
}
globalThis.MAOECore={get init(){return init},get step(){return step}};
globalThis.MAOEScene={get levels(){return levels}};
const last=()=>views.at(-1);
const emit=v=>views.push(v);
const detached=()=>{
  assert.equal(frames.size,0);
  for(const el of [surface,window,document])assert.equal(el.active().length,0);
  assert.equal(surface.capture,null);
};
"""


def simulate(checks):
    program = NODES.encode("ascii") + runner.script(PLAN, 200) + checks.encode("ascii")
    subprocess.run([NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
                   cwd=TOOLS.parent, input=program, timeout=8, check=True,
                   env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})


class Runner(unittest.TestCase):
    def test_restricted_map_explicit_threshold_and_deterministic_bytes(self):
        script = runner.script(PLAN, 200)
        self.assertTrue(script.isascii())
        self.assertEqual(script, runner.script(dict(reversed(list(PLAN.items()))), 200))
        self.assertNotEqual(script, runner.script(PLAN, 201))
        self.assertNotRegex(script, rb"https?://|\b(?:fetch|import|eval|Image|localStorage)\b")
        for threshold in [0, True, -10, 2.4, "200", 2**31, None]:
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                runner.script(PLAN, threshold)
        for cfg in [dict(PLAN, rejump=True), dict(PLAN, rejump=True, restLevel=1),
                    dict(PLAN, file="x"), dict(PLAN, action="constructor"), {}]:
            with self.assertRaisesRegex(ValueError, "^JUMP_PLAN$"):
                runner.script(cfg, 200)

    def test_clock_and_all_levels(self):
        simulate(r"""
          for(const id of [0,true,1.5,"1",9])assert.throws(
            ()=>MAOERunner.mount(surface,emit,id),/JUMP_LEVEL/);
          const game=MAOERunner.mount(surface,emit);
          assert.throws(()=>MAOERunner.mount(surface,emit),/JUMP_BINDING/);
          assert.deepEqual(last(),{level:1,round:1,frame:0,x:2,y:3,grounded:true,
                                    phase:"PLAYING",input:null,events:[]});
          assert(Object.isFrozen(last())&&Object.isFrozen(last().events));
          for(let i=1;i<=60;i++)at(1000*i/60);
          assert.equal(last().frame,120);assert(inputs.every(x=>x===null));
          assert.equal(JSON.stringify(views).includes("private"),false);
          for(let i=2;i<=8;i++){
            assert(game.load(i));
            assert.equal(last().level,i);assert.equal(last().round,i);
            assert.equal(last().grounded,i!==8);
          }
          at(1010);assert.deepEqual(last().events,["LAND"]);
          assert(game.restart());assert.equal(last().level,8);
          assert.equal(last().frame,0);assert.equal(new Set(starts).size,9);
          assert.throws(()=>game.load(9),/JUMP_LEVEL/);
          game.close();detached();
        """)

    def test_threshold_release_and_input_does_not_reach_earlier_ticks(self):
        simulate(r"""
          const game=MAOERunner.mount(surface,emit);
          assert(mouse("down"));assert.equal(surface.capture,7);
          clock=199;assert(mouse("up"));assert.equal(surface.capture,null);
          at(200);assert.equal(last().frame,24);assert.equal(inputs.at(-1),"S");
          assert.equal(last().input,"SHORT");assert.equal(last().y,2);
          assert.deepEqual(last().events,["JUMP"]);assert.equal(last().grounded,false);
          at(209);assert.deepEqual(last().events,["LAND"]);
          assert(key("down"));clock=300;key("down",{repeat:true});
          mouse("down");mouse("up");at(408);
          assert.equal(inputs.filter(Boolean).length,1);
          clock=409;assert(key("up"));key("up");
          at(417);assert.equal(last().input,"LONG");assert.equal(last().y,1);
          at(500);assert.deepEqual(inputs.filter(Boolean),["S","L"]);
          assert.equal(last().grounded,true);game.close();detached();
        """)

    def test_cancel_pause_focus_and_mixed_inputs(self):
        simulate(r"""
          const game=MAOERunner.mount(surface,emit);
          for(const opts of [{isPrimary:false},{isTrusted:false},{buttons:2},{pointerType:"pen"}]){
            assert(!mouse("down",opts));mouse("up");
          }
          for(const opts of [{isTrusted:false},{target:{}},{ctrlKey:true},{isComposing:true}]){
            assert(!key("down",opts));key("up");
          }
          key("down",{repeat:true});key("up");
          for(const abort of [()=>mouse("cancel"),()=>mouse("move",{buttons:0}),
            ()=>surface.fire("lostpointercapture",{pointerId:7}),
            ()=>key("down",{code:"Escape"}),()=>window.fire("blur")]){
            mouse("down");mouse("up",{pointerId:8});
            assert.equal(surface.capture,7);
            abort();assert.equal(surface.capture,null);mouse("up");
          }
          at(9000);assert.equal(inputs.length,0);
          window.fire("focus");key("down");key("up");
          document.hidden=true;document.fire("visibilitychange");
          at(19000);assert.equal(inputs.length,0);
          document.hidden=false;document.fire("visibilitychange");
          at(19010);assert.deepEqual(inputs,[null]);
          key("down");key("up",{target:{}});at(19020);
          assert.deepEqual(inputs,[null,null]);game.close();detached();
        """)

    def test_stale_callbacks_and_pending_releases_do_not_cross_rounds(self):
        simulate(r"""
          const game=MAOERunner.mount(surface,emit);
          const stale=[...frames.values()][0],old=surface.active()[0].fn;
          mouse("down");mouse("up");game.restart();stale(9000);
          assert.equal(inputs.length,0);at(10);assert.deepEqual(inputs,[null]);
          mouse("down");game.load(2);mouse("up");old({isTrusted:true});
          at(20);assert.deepEqual(inputs,[null,null]);
          key("down");window.fire("pagehide");game.close();at(30);
          assert.equal(game.restart(),false);assert.equal(game.load(1),false);detached();
          const newGame=MAOERunner.mount(surface,emit);
          key("up");at(40);assert.deepEqual(inputs,[null,null,null]);newGame.close();
        """)

    def test_natural_terminals_stop_and_restart_from_original_init(self):
        simulate(r"""
          const game=MAOERunner.mount(surface,emit);
          for(const [status,tag,expected] of [["failed","ouch","HURT"],["failed","fall","FALL"],
                                             ["won","goal","GOAL"]]){
            fault=s=>{s.status=status;return [tag]};
            mouse("down");at(clock+100);
            assert.equal(last().phase,status.toUpperCase());
            assert.deepEqual(last().events,[expected]);assert.equal(last().frame,1);
            detached();assert(game.restart());assert.equal(last().frame,0);
            assert.equal(last().phase,"PLAYING");
          }
          assert.equal(new Set(starts).size,4);
          change=s=>{s.left++};assert.throws(()=>game.restart(),/JUMP_REPLAY/);detached();
        """)

    def test_invalid_state_events_and_callbacks_fail_closed(self):
        simulate(r"""
          for(const invalid of [s=>["rise"],s=>["goal"],s=>["fall"],s=>["unbound"],
            s=>["spring","land"],s=>{s.time=0;return []},s=>{s.status="won";return []},
            s=>{s.left=NaN;return []},s=>{throw Error("private")}]){
            fault=invalid;const game=MAOERunner.mount(surface,emit);
            assert.throws(()=>at(clock+20),/^Error: JUMP_(EVENT|STATE|STEP)$/);
            detached();assert.equal(game.restart(),false);
          }
          assert.throws(()=>MAOERunner.mount(surface,()=>{throw Error("private")}),/JUMP_BINDING/);
          detached();
        """)


if __name__ == "__main__":
    unittest.main()
