"""Only synthetic thermal nodes, controlled frames and a manual monotonic clock."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import helmet_cooling as cooling  # noqa: E402

NODE = HERE.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
GOOD = dict(sameRound=True, crossed=True, cooled=True, frames=8, elapsedMs=8000)
START, BAD = "COOLING_START", "COOLING_READOUT"
UNSTABLE, TIMEOUT = "COOLING_UNSTABLE", "COOLING_TIMEOUT"


class Cooling(unittest.TestCase):
    def test_envelope(self):
        self.assertEqual(cooling.CODES, {START, BAD, UNSTABLE, TIMEOUT})
        for ms, frames in ((1, 2), (35000, 16384), (8000, 8)):
            self.assertTrue(cooling.valid(dict(GOOD, elapsedMs=ms, frames=frames)))
        for bad in [None, TIMEOUT, False, {}, [], dict(GOOD, raw=70), dict(GOOD, frames=1),
                    dict(GOOD, frames=16385), dict(GOOD, elapsedMs=0), dict(GOOD, elapsedMs=35001)]:
            self.assertFalse(cooling.valid(bad))
        for k, v in GOOD.items():
            self.assertFalse(cooling.valid({j: n for j, n in GOOD.items() if j != k}))
            for bad in (None, -1, str(v), False, 1 if type(v) is bool else True, float(v)):
                self.assertFalse(cooling.valid(dict(GOOD, **{k: bad})))

    def batch(self, cases):
        expr = cooling.expression()
        self.assertNotRegex(expr, r"dispatchEvent|preventDefault|fetch\(|https?://|eval\(|import\(")
        self.assertNotRegex(expr, r"\.click\(|\.focus\(|\.getContext|setAttribute|\.remove\(")
        program = json.dumps([expr, MOCK, [setup for setup, _ in cases]])
        result = subprocess.run(
            [NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"], cwd=HERE,
            input=("const [expr,mock,setups]=" + program + ";\n" + RUN).encode(),
            timeout=10, capture_output=True, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[-600:])
        for row, (setup, expected) in zip(json.loads(result.stdout), cases, strict=True):
            with self.subTest(setup=setup):
                self.assertEqual(row, expected)
                self.assertEqual(cooling.valid(row), isinstance(expected, dict))

    def test_natural_idle_and_raw_actual_not_target_or_rounded_value(self):
        self.batch([
            ("", GOOD),
            ("data.setpoint='64';data.actual='74';sync()", GOOD),
            ("data.setpoint='74';data.actual='64';sync()", GOOD),
            ("hook=()=>{data.setpoint='72'}", GOOD),
            ("hook=()=>{data.setpoint='69'}", GOOD),
            # Raw drop is less than one despite a whole degree of apparent display change.
            ("hook=()=>{data.actual='69.001'}", TIMEOUT),
            ("hook=()=>{data.actual='70';data.setpoint='50'}", TIMEOUT),
            ("hook=()=>{data.rest='9.9999'}", TIMEOUT),
            ("hook=i=>{if(i<12)data.actual='70'}", dict(GOOD, frames=12, elapsedMs=12000)),
            ("hook=()=>{data.rest='10'}", GOOD),
            ("hook=()=>{data.rest='10';data.actual='70'}", TIMEOUT),
            ("hook=()=>{data.rest='2';data.actual='68'}", TIMEOUT),
            ("hook=()=>records.push({type:'childList',removedNodes:[new HTMLElement()]})", GOOD),
            *[(f"data.{k}='{v}';sync()", START) for k, v in (
                ("setpoint", "63.99"), ("setpoint", "74.01"), ("actual", "63.999"),
                ("actual", "74.001"), ("rest", "10"), ("rest", "12.4"),
            )],
        ])

    def test_invalid_numbers_and_display_conflicts(self):
        self.batch([
            *[(f"data.{k}='{v}'", BAD) for k in ("setpoint", "actual", "rest")
              for v in ("", "-1", "1.00", " 65", "Infinity", "NaN", "0x40", "8e400")],
            ("data.actual='92.1';sync()", BAD),
            ("data.setpoint='27.9';sync()", BAD),
            ("data.round='0'", BAD),
            ("data.hits='3'", BAD),
            ("data.presses='01'", BAD),
            ("Object.setPrototypeOf(data,{rest:'2'});delete data.rest", BAD),
            ("hook=()=>{data.actual='NaN'}", BAD),
            ("hook=()=>{data.rest='Infinity'}", BAD),
            ("nodes.actual.hidden=true", BAD),
            ("nodes.idle.innerText='10'", BAD),
            ("nodes.reading.innerText='71'", BAD),
            ("nodes.actual.innerText='70'", BAD),
            ("nodes.actual.children=[{}]", BAD),
            ("covered=true", BAD),
        ])

    def test_interference_and_transient_removal(self):
        self.batch([
            *[(f"hook=()=>{{nodes.{k}=new HTMLElement()}}", UNSTABLE)
              for k in ("surface", "instrument", "actual", "reading", "idle", "state")],
            ("hook=()=>{records.push({type:'attributes'})}", UNSTABLE),
            ("hook=()=>records.push({type:'childList',removedNodes:[nodes.actual]})", UNSTABLE),
            ("hook=()=>records.push({type:'childList',removedNodes:[nodes.instrument]})", UNSTABLE),
            ("hook=()=>{sameId=true}", UNSTABLE),
            ("hook=()=>{data.round='3'}", UNSTABLE),
            ("hook=()=>{data.hits='0'}", UNSTABLE),
            ("hook=()=>{data.presses='3'}", UNSTABLE),
            ("hook=()=>{data.rest='1'}", UNSTABLE),
            ("hook=()=>{nodes.actual.isContentEditable=true}", UNSTABLE),
            ("hook=()=>{document.hidden=true}", UNSTABLE),
            ("hook=()=>{status.privateInput=true}", UNSTABLE),
            ("hook=()=>{status.denied=true}", UNSTABLE),
            ("hook=()=>{throwRead=true}", UNSTABLE),
            ("hook=()=>event('pointerdown')", UNSTABLE),
            ("hook=()=>event('keydown')", UNSTABLE),
            ("hook=()=>event('blur')", UNSTABLE),
            ("hook=()=>event('click',false)", GOOD),
        ])

    def test_clock_and_frame_limits(self):
        self.batch([
            ("noFrames=true", TIMEOUT),
            ("stamp=()=>0", TIMEOUT),
            ("stamp=i=>Math.ceil(i/2)", dict(GOOD, frames=4)),
            ("stamp=i=>i===3?0:i", UNSTABLE),
            ("stamp=()=>Infinity", UNSTABLE),
            ("hook=i=>{if(i===3)clock=0}", UNSTABLE),
            ("hook=()=>{clock=NaN}", UNSTABLE),
            ("hook=()=>{clock=35001}", TIMEOUT),
            ("hook=()=>{data.rest='2';clock=0}", TIMEOUT),
        ])


RUN = r"""
const vm=require("node:vm");
(async()=>{
  const rows=[];
  for(const setup of setups){
    const ctx=vm.createContext({AbortController},{codeGeneration:{strings:false,wasm:false}});
    const code=mock+"\n"+setup+"\n;const pending="+expr+";\npump();pending";
    const result=await vm.runInContext(code,ctx,{timeout:3000});
    vm.runInContext("clean()",ctx);
    rows.push(result);
  }
  console.log(JSON.stringify(rows))
})().catch(error=>{console.error(error);process.exitCode=1});
"""

MOCK = r"""
"use strict";
const window=globalThis,innerWidth=1366,innerHeight=768;
let clock=0,raf=null,timer=null,hook=()=>{},stamp=i=>i,noFrames=false;
let covered=false,throwRead=false,sameId=false,records=[],watching=false;
const performance={now:()=>clock},listeners=new Map();
const status={ready:true,privateInput:false,denied:false};
globalThis.statusForDesktop=()=>status;
class HTMLElement{
  children=[];isConnected=true;parentNode=null;
  closest(){return null}
  contains(other){return this===other||other.parentNode===this}
  checkVisibility(){return true}
}
class HTMLCanvasElement extends HTMLElement{}
class HTMLOutputElement extends HTMLElement{}
const nodes={surface:new HTMLCanvasElement(),reading:new HTMLOutputElement(),
  instrument:new HTMLElement(),actual:new HTMLElement(),idle:new HTMLElement(),
  state:new HTMLElement()};
const ids=Object.keys(nodes);
const document={
  hidden:false,
  querySelectorAll(s){
    if(throwRead)throw Error("never return this detail");
    const el=nodes[s.slice(1)];
    return sameId?[el,el]:[el]
  },
  createRange(){
    return {
      selectNodeContents(el){this.el=el},
      getClientRects(){
        const x=ids.indexOf(Object.keys(nodes).find(k=>nodes[k]===this.el))*20;
        return [{left:x,top:0,width:10,height:10,right:x+10,bottom:10}]
      }
    }
  },
  elementFromPoint(x,y){return covered?null:nodes[ids[Math.floor(x/20)]]}
};
for(const k of ids)nodes[k].parentNode=["surface","instrument"].includes(k)
  ?document:nodes.instrument;
const data=nodes.surface.dataset={
  round:"2",hits:"1",presses:"2",rest:"2",setpoint:"70",actual:"70"
};
function sync(){
  nodes.reading.innerText=String(Number(Number(data.setpoint).toFixed(1)));
  nodes.actual.innerText=Number(data.actual).toFixed(1);
  nodes.idle.innerText=String(Math.min(10,Math.floor(Number(data.rest))));
}
sync();
class MutationObserver{
  observe(){watching=true}
  disconnect(){watching=false}
  takeRecords(){const batch=records;records=[];return batch}
}
window.addEventListener=(type,fn,opts)=>listeners.set(type,{fn,signal:opts.signal});
function event(type,isTrusted=true){listeners.get(type).fn({type,isTrusted,target:window})}
function requestAnimationFrame(fn){raf=fn;return 1}
function cancelAnimationFrame(){raf=null}
function setTimeout(fn,ms){if(ms!==35000)throw Error("deadline");timer=fn;return 2}
function clearTimeout(){timer=null}
function pump(){
  const baseline=Number(data.actual);
  for(let i=1;i<=17000&&timer;i++){
    if(noFrames||clock>=35000){timer();break}
    clock+=1000;
    data.rest=String(2+i);
    data.actual=String(baseline-1);
    hook(i);
    sync();
    if(raf){const cb=raf;raf=null;cb(stamp(i))}
  }
}
function clean(){
  if(raf||timer||watching||Array.from(listeners.values()).some(x=>!x.signal.aborted))
    throw Error("leaked resource")
}
"""


if __name__ == "__main__":
    unittest.main()
