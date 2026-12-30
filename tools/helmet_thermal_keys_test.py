"""Keyboard dial adapter, exercised on the existing in-memory thermal scene harness."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import helmet_surface as surface  # noqa: E402
import helmet_thermal_keys as keys  # noqa: E402
import helmet_thermal_test as thermal  # noqa: E402

NODE = HERE.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
PAIR = {"x": 305, "y": 658, "degrees": 5}
_EVENTS = r"""
HTMLElement.prototype.addEventListener=function(type,fn,{signal}={}){
  if(!this.listeners.has(type))this.listeners.set(type,[]);
  this.listeners.get(type).push({fn,signal});
};
HTMLElement.prototype.fire=function(type,fields={}){
  const event={type,isTrusted:true,target:this,currentTarget:this,defaultPrevented:false,
    preventDefault(){this.defaultPrevented=true},...fields};
  for(const {signal,fn} of this.listeners.get(type)||[])if(!signal?.aborted)fn(event);
  return event.defaultPrevented;
};
HTMLCanvasElement.prototype.setPointerCapture=function(id){this.captured=id};
HTMLCanvasElement.prototype.releasePointerCapture=function(id){this.captured=null};
HTMLCanvasElement.prototype.hasPointerCapture=function(id){return this.captured===id};
let focused=true,hit=true,onMove=()=>{},onDown=()=>{},reads=0;
const log=[];
document.hasFocus=()=>focused;
function focus(){document.activeElement=nodes.surface}
function key(key,extra={}){return nodes.surface.fire("keydown",{key,code:key,...extra})}
function send(type,id=1){
  const event={pointerId:id,button:0,buttons:type==="pointerup"?0:1,isPrimary:true,
    clientX:100,clientY:200};
  nodes.surface.fire(type,event);window.fire(type,event)
}
function counters(pressed,hits,pointerPressed=0,pointerHits=0){
  const d=nodes.surface.dataset;
  assert.equal(d.keyPresses,String(pressed));assert.equal(d.keyHits,String(hits));
  assert.equal(d.presses,String(pointerPressed));assert.equal(d.hits,String(pointerHits));
}
change=ctrl=>{
  ctrl.down=function(...args){
    assert.equal(this,ctrl);log.push(["down",...args]);onDown();return hit;
  };
  ctrl.move=function(...args){assert.equal(this,ctrl);log.push(["move",...args]);onMove()};
  for(const name of ["up","cancel"])
    ctrl[name]=function(...args){assert.equal(this,ctrl);log.push([name,...args])};
  ctrl.readValue=()=>{reads++;return values.reading};
};
"""


class ThermalKeysTest(unittest.TestCase):
    def exercise(self, body, factor=1):
        options = dict(thermal.OPTIONS, width=390*factor, height=844*factor)
        adapter = surface.script(options).decode("ascii")
        anchor = "    pointers(run);"
        self.assertEqual(adapter.count(anchor), 1)
        adapter = adapter.replace(anchor, anchor + keys.script(PAIR))
        params = json.dumps([adapter, thermal.PRELUDE + _EVENTS])
        source = (f"const [adapter,mocks]={params};\n" + thermal.DRIVER
                  + f"run('',{json.dumps(body)})")
        result = subprocess.run(
            [NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"], cwd=HERE,
            input=source.encode(), timeout=8, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[-1600:])

    def test_exact_mapping_and_optional_markup(self):
        self.assertIsNone(keys.validate(PAIR))
        self.assertEqual(keys.script(PAIR), keys.script(dict(reversed(list(PAIR.items())))))
        self.assertTrue(keys.script(PAIR).isascii())
        self.assertIn("#surface:focus-visible", keys.STYLE)
        self.assertEqual(keys.HINT, "左右方向键微调")
        for bad in (None, {}, (), [305, 658, 5], dict(PAIR, extra=1), dict(PAIR, x=304),
                    dict(PAIR, y=659), dict(PAIR, degrees=-5), dict(PAIR, x=305.0),
                    dict(PAIR, y=True), dict(PAIR, degrees="5"), dict(PAIR, degrees=5.0)):
            with self.subTest(bad=bad):
                for fn in (keys.validate, keys.script):
                    with self.assertRaisesRegex(ValueError, "THERMAL_KEYS"):
                        fn(bad)
        for forbidden in ("dispatchEvent", "PointerEvent", ".focus(", "setTimeout", ".paint(",
                          "dataset.setpoint", "dataset.actual", "dataset.rest"):
            self.assertNotIn(forbidden, keys.script(PAIR))

    def test_two_directions_and_original_sampling(self):
        for factor in (1, 2):
            with self.subTest(factor=factor):
                self.exercise(f"const factor={factor};" + r"""
                  assert.equal(nodes.surface.tabIndex,0);
                  assert.equal(document.activeElement,undefined);
                  tick();shown();focus();counters(0,0);
                  for(const [direction,expected] of [["ArrowLeft",648.41],["ArrowRight",667.59]]){
                    assert.ok(key(direction));
                    const [down,move,up]=log.splice(0);
                    assert.deepEqual(down,["down",305*factor,658*factor]);
                    assert.equal(move[0],"move");assert.equal(move.length,3);
                    assert.ok(Math.abs(move[1]/factor-304.58)<.01);
                    assert.ok(Math.abs(move[2]/factor-expected)<.01);
                    assert.ok(Math.abs(Math.hypot(move[1]/factor-195,move[2]/factor-658)-110)<1e-9);
                    assert.deepEqual(up,["up"]);
                  }
                  assert.equal(reads,1);counters(2,2);shown();
                  Object.assign(values,{reading:75.214,actual:60.3,idle:7.6});
                  tick();shown();assert.equal(nodes.reading.textContent,"75.2");
                  counters(2,2);
                """, factor)

    def test_no_focus_theft_or_key_repeats(self):
        self.exercise(r"""
          const left="ArrowLeft";
          focus();assert.ok(!key(left));tick();
          document.activeElement=nodes.restart;assert.ok(!key(left));focus();
          for(const extra of [{repeat:true},{isTrusted:false},{ctrlKey:true},{shiftKey:true},
              {altKey:true},{metaKey:true},{isComposing:true},{code:"Numpad4"},{target:nodes.restart}])
            assert.ok(!key(left,extra));
          for(const name of ["ArrowUp","ArrowDown","Home","Enter"," ","Tab"])assert.ok(!key(name));
          document.hidden=true;assert.ok(!key(left));document.hidden=false;
          focused=false;assert.ok(!key(left));focused=true;
          nodes.surface.isConnected=false;assert.ok(!key(left));nodes.surface.isConnected=true;
          key(left,{defaultPrevented:true});
          counters(0,0);assert.deepEqual(log,[]);shown();
          hit=false;assert.ok(key(left));counters(1,0);
          assert.deepEqual(log,[["down",305,658]]);shown();
        """)

    def test_pointer_miss_capture_and_multiple_pointers(self):
        self.exercise(r"""
          tick();focus();send("pointerdown");counters(0,0,1,1);
          assert.ok(!key("ArrowLeft"));assert.equal(log.length,1);
          window.fire("pointerdown",{pointerId:2,isPrimary:false});
          send("pointerup");assert.ok(!key("ArrowRight"));assert.equal(log.length,2);
          window.fire("pointercancel",{pointerId:2});assert.ok(key("ArrowRight"));
          counters(1,1,1,1);hit=false;send("pointerdown");
          assert.ok(!key("ArrowLeft"));send("pointerup");hit=true;
          assert.ok(key("ArrowLeft"));counters(2,2,2,1);
          send("pointerdown");window.fire("blur");
          assert.deepEqual(log.at(-1),["cancel"]);
          assert.ok(key("ArrowLeft"));counters(3,3,3,2);shown();
        """)

    def test_focus_loss_reentry_and_disposal(self):
        self.exercise(r"""
          tick();focus();onDown=()=>{assert.ok(!key("ArrowLeft"))};
          onMove=()=>{document.activeElement=nodes.restart};
          key("ArrowRight");counters(1,0);
          assert.deepEqual(log.map(x=>x[0]),["down","move","cancel"]);
          assert.equal(document.activeElement,nodes.restart);assert.ok(!key("ArrowLeft"));
          const stale=nodes.surface;nodes.restart.fire("click");tick();shown();counters(0,0);
          assert.equal(nodes.surface.tabIndex,0);assert.notEqual(document.activeElement,nodes.surface);
          document.activeElement=stale;
          stale.fire("keydown",{key:"ArrowLeft",code:"ArrowLeft"});assert.equal(log.length,3);
          focus();onMove=()=>{};assert.ok(key("ArrowRight"));counters(1,1);
          window.fire("pagehide");assert.ok(!key("ArrowRight"));assert.equal(log.length,6);
          assert.equal(disposed,2);assert.equal(released,2);hidden();
        """)

    def test_original_gesture_failure_cancels_then_disposes(self):
        self.exercise(r"""
          tick();focus();onMove=()=>{throw Error("failed")};
          key("ArrowRight");failed("INPUT");counters(1,0);
          assert.deepEqual(log.map(x=>x[0]),["down","move","cancel"]);
        """)
        self.exercise(r"""
          tick();focus();hit=1;key("ArrowLeft");failed("INPUT");counters(1,0);
          assert.deepEqual(log,[["down",305,658]]);
        """)


if __name__ == "__main__":
    unittest.main()
