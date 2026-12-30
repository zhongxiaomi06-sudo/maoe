"""Synthetic isolated-world fixture with controlled rectangles, frames and clock."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import helmet_workshop_watch as watch  # noqa: E402

NODE = HERE.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
ROW = dict(round=1, accepted=2, presses=3, forwarded=3, cancels=1, hits=2, picks=1, drops=1,
           ready=True, done=False, selected=False, pending=False, elapsedMs=0, frames=0)


class Watch(unittest.TestCase):
    def test_strict_shapes_and_modes(self):
        for mode in (True, None, {}, [], "work ", "SAMPLE", "sample');console.log()//"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                watch.expression(mode)
            self.assertIs(watch.valid(ROW, mode), False)
        for key, value in ROW.items():
            for bad in (None, str(value), -1, 2**53, int(value) if type(value) is bool else True):
                self.assertFalse(watch.valid(dict(ROW, **{key: bad}), "sample"), key)
            self.assertFalse(watch.valid({k: v for k, v in ROW.items() if k != key}, "sample"))
        for row in [
            None, {}, [], dict(ROW, extra=0), dict(ROW, round=0), dict(ROW, accepted=3),
            dict(ROW, ready=False), dict(ROW, hits=1), dict(ROW, drops=0), dict(ROW, presses=2),
            dict(ROW, forwarded=2), dict(ROW, cancels=2), dict(ROW, done=True, selected=True),
            dict(ROW, done=True, pending=True), dict(ROW, selected=True, picks=0, drops=2),
        ]:
            self.assertFalse(watch.valid(row, "sample"), row)
        self.assertTrue(watch.valid(ROW, "sample"))
        pair = dict(ROW, second=False, confirming=False, stitches=0, craft=0)
        for ms, frames, passed in [(36000, 89, False), (36000, 90, True),
                                   (48000, 90, True), (48001, 90, False)]:
            self.assertIs(watch.valid(dict(pair, elapsedMs=ms, frames=frames),
                                      "travel", "second"), passed)
        self.assertIn("travel?48000:6000", watch.expression("travel", "second"))
        self.assertIn("travel?30000:6000", watch.expression("travel"))
        self.assertTrue(watch.valid(ROW, "work"))
        self.assertFalse(watch.valid(dict(ROW, frames=1), "sample"))
        self.assertFalse(watch.valid(dict(ROW, pending=True), "work"))
        for mode, low, high, minimum in [("work", 0, 6000, 1), ("travel", 3500, 30000, 90)]:
            for ms, n, expected in [
                (low, minimum, True), (high, 4096, True), (low-1, minimum, False),
                (high+1, minimum, False), (high, minimum-1, False), (low, 4097, False),
            ]:
                row = dict(ROW, elapsedMs=ms, frames=n)
                self.assertIs(watch.valid(row, mode), expected, (mode, ms, n))

    def check_js(self, mode, cases, context=None):
        js = watch.expression(mode, context=context)
        self.assertNotRegex(js, r"innerText|textContent|\.data\b|innerHTML|\.click\(|dispatchEvent")
        self.assertNotRegex(js, r"fetch\(|import\(|eval\(|https?://|\.toDataURL|\.getContext")
        args = [js, [case for case, _ in cases], MOCK]
        proc = subprocess.run(
            [NODE, "--input-type=commonjs", "-"], cwd=HERE, timeout=10, capture_output=True,
            env={"HOME": "/dev/null", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
            input=(f"const [expr,cases,mock]={json.dumps(args)};\n" + RUN).encode(),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode()[-1300:])
        for actual, (setup, expected) in zip(json.loads(proc.stdout), cases, strict=True):
            with self.subTest(setup=setup):
                self.assertEqual(actual, expected)
                self.assertIs(watch.valid(actual, mode, context=context), type(expected) is dict)

    def test_second_context_is_explicit_and_strict(self):
        first = dict(ROW, second=False, confirming=False, stitches=0, craft=0)
        other = dict(first, round=2, second=True)
        self.assertNotIn("confirmDesign", watch.expression("sample"))
        self.assertIs(watch.valid(first, "sample", context="second"), True)
        self.assertIs(watch.valid(other, "sample", context="second"), True)
        self.assertIs(watch.valid(ROW, "sample", context="second"), False)
        self.assertIs(watch.valid(other, "sample"), False)
        for context in (False, 1, "SECOND", "second ", "second');throw 0", {}, []):
            with self.assertRaisesRegex(ValueError, "^WORKSHOP_MODE$"):
                watch.expression("sample", context=context)
            self.assertFalse(watch.valid(other, "sample", context=context))
        for row in (dict(first, stitches=1), dict(first, confirming=True), dict(other, round=1),
                    dict(other, done=True), dict(other, confirming=True, stitches=1),
                    dict(other, confirming=True, pending=True), dict(other, confirming=True,
                                                                     selected=True),
                    dict(other, second=1), dict(other, confirming=0), dict(other, stitches=True),
                    dict(other, stitches=1.0), dict(other, stitches=9), dict(other, extra=2)):
            self.assertFalse(watch.valid(row, "sample", context="second"))

    def test_second_matches_confirmation_button_and_counters(self):
        start = 'data.second=data.stitches=data.confirming=data.craft="0";'
        second = start + 'data.round="2";data.second="1";'
        confirm = second + 'data.confirming="1";design.hidden=false;design.visible=true;'
        first = dict(ROW, second=False, confirming=False, stitches=0, craft=0)
        other = dict(first, round=2, second=True)
        self.check_js("sample", [
            (start, first),
            (start+"win()", dict(first, done=True)),
            (start+"win();covered=nextChapter", "WORKSHOP_LAYOUT"),
            (second, other),
            (confirm, dict(other, confirming=True)),
            (second+'data.stitches="8";data.craft="6";win()',
             dict(other, done=True, stitches=8, craft=6)),
            (second+'data.round="3"', dict(other, round=3)),
            (second+'data.confirming="1"', "WORKSHOP_LAYOUT"),
            (second+"design.visible=true", "WORKSHOP_LAYOUT"),
            (second+"design.hidden=false", "WORKSHOP_LAYOUT"),
            (second+"duplicate='confirmDesign'", "WORKSHOP_LAYOUT"),
            (confirm+"design.disabled=true", "WORKSHOP_LAYOUT"),
            (confirm+"covered=design", "WORKSHOP_LAYOUT"),
            (confirm+"design.box=rect(600,360,200,60)", "WORKSHOP_LAYOUT"),
            (confirm+"guide.visible=false", "WORKSHOP_LAYOUT"),
            (confirm+"covered=canvas", "WORKSHOP_LAYOUT"),
            (confirm+"data.stitches='1'", "WORKSHOP_STATE"),
            (start+"data.stitches='1'", "WORKSHOP_STATE"),
            (second+"win()", "WORKSHOP_STATE"),
            *[(second+bad, "WORKSHOP_STATE") for bad in (
                "delete data.second", "data.second='true'", "data.confirming='01'",
                "delete data.craft", "data.craft='7'", "data.craft='00'",
                "data.stitches='08'", "data.stitches='9'", "data.stitches='1.0'",
                "Object.setPrototypeOf(data,{stitches:'0'});delete data.stitches",
            )],
        ], context="second")

    def test_second_must_not_change_while_waiting(self):
        start = ('data.round="2";data.second="1";data.stitches="8";'
                 'data.confirming="0";data.craft="5";')
        self.check_js("travel", [
            (start, dict(ROW, round=2, second=True, confirming=False, stitches=8, craft=5,
                         frames=175, elapsedMs=3500)),
            (start+"hook=()=>{data.stitches='7'}", "WORKSHOP_UNSTABLE"),
            *[(start+f"hook=()=>attr('data-{key}','{old}')", "WORKSHOP_UNSTABLE")
              for key, old in (("second", 0), ("stitches", 7), ("confirming", 1), ("craft", 4))],
        ], context="second")

    def test_sample_counts_and_visible_controls(self):
        self.check_js("sample", [
            ("", ROW),
            ("win()", dict(ROW, done=True)),
            ("data.pending='1'", dict(ROW, pending=True)),
            ("data.selected='1'", dict(ROW, selected=True)),
            ("canvas.box=rect(0,0,1366,768)", ROW),
            ("innerWidth=1920;innerHeight=1080;canvas.box=rect(0,0,1920,1080)", ROW),
            *[(bad, "WORKSHOP_LAYOUT") for bad in [
                "canvas.visible=false", "canvas.width=0", "canvasCount=2", "duplicate='surface'",
                "duplicate='guide'", "canvas.private=true", "covered=canvas", "covered=restart",
                "canvas.box=rect(5,0,1360,768)", "canvas.box=rect(22,0,1365,768)",
                "guide.box=rect(-3,700,220,28)", "guide.childNodes=[]", "guide.ink=false",
                "guide.scrollWidth+=2", "guide.box=rect(90,740,200,40)", "guide.maskImage='url(x)'",
                "guide.clipInk=true", "restart.disabled=true", "restart.visible=false",
                "restart.scrollHeight+=3", "win();again.visible=false", "win();covered=again",
                "win();resultPanel.box=rect(1150,22,300,210)", "resultPanel.hidden=false",
                "guide.parentElement=clipper;clipper.overflowY='hidden'",
            ]],
            *[(bad, "WORKSHOP_STATE") for bad in [
                "data.ready='0'", "data.ready='true'", "delete data.hits", "data.picks='01'",
                "data.forwarded='4'", "data.drops='1.0'", "data.accepted='3'", "data.cancels='2'",
                "data.hits='0'", "data.round='0'", "data.round='9007199254740992'",
                "Object.setPrototypeOf(data,{pending:'0'});delete data.pending",
                "data.pending='1';win()", "data.selected='1';win()",
            ]],
        ])

    def test_travel_requires_elapsed_time_distinct_frames_and_stable_round(self):
        self.check_js("travel", [
            ("", dict(ROW, elapsedMs=3500, frames=175)),
            ("delta=50", dict(ROW, elapsedMs=4500, frames=90)),
            ("stamp=i=>Math.ceil(i/2)", dict(ROW, elapsedMs=3580, frames=90)),
            ("stamp=i=>i===3?1:i", "WORKSHOP_UNSTABLE"),
            ("stamp=()=>0", "WORKSHOP_TIMEOUT"),
            ("delta=400", "WORKSHOP_TIMEOUT"),
            ("paused=true", "WORKSHOP_TIMEOUT"),
            ("hook=()=>{data.round='2'}", "WORKSHOP_UNSTABLE"),
            ("hook=()=>{data.accepted='1'}", "WORKSHOP_UNSTABLE"),
            ("hook=()=>{canvas.visible=false}", "WORKSHOP_LAYOUT"),
            ("hook=()=>{records.push({type:'childList',removedNodes:[canvas]})}",
             "WORKSHOP_UNSTABLE"),
            ("hook=()=>{attr('data-presses','3');attr('data-presses','4')}",
             "WORKSHOP_UNSTABLE"),
            ("hook=()=>{attr('data-ready','0')}", "WORKSHOP_UNSTABLE"),
        ])

    def test_work_allows_already_completed_and_observes_pending_until_clear(self):
        self.check_js("work", [
            ("", ROW),
            ("win()", dict(ROW, done=True)),
            ("data.pending='1';hook=i=>{if(i===125)data.pending='0'}",
             dict(ROW, elapsedMs=2500, frames=125)),
            ("data.pending='1';hook=i=>{if(i===55){data.pending='0';win()}}",
             dict(ROW, done=True, elapsedMs=1100, frames=55)),
            ("data.pending='1';hook=()=>{data.presses=data.forwarded='4'}", "WORKSHOP_UNSTABLE"),
            ("data.pending='1';hook=()=>{data.round='2';data.pending='0'}", "WORKSHOP_UNSTABLE"),
            ("data.pending='1'", "WORKSHOP_TIMEOUT"),
        ])


RUN = r"""
const vm=require("node:vm");
(async()=>{
  const out=[];
  for(const setup of cases){
    const body=mock+"\n"+setup+";\nconst result="+expr+";\npump();result";
    const ctx=vm.createContext({},{codeGeneration:{strings:false,wasm:false}});
    out.push(await vm.runInContext(body,ctx,{timeout:1000}));
  }
  process.stdout.write(JSON.stringify(out))
})().catch(e=>{console.error(e);process.exitCode=1})
"""

MOCK = r"""
let innerWidth=1366,innerHeight=768;
function rect(left,top,width,height){
  return {left,top,width,height,right:left+width,bottom:top+height}
}
class HTMLElement {
  constructor(x,y,w,h){
    Object.assign(this,{isConnected:true,hidden:false,visible:true,ink:true,
      clientWidth:w,clientHeight:h,scrollWidth:w,scrollHeight:h,clientLeft:0,clientTop:0,
      childNodes:[{nodeType:3,owner:this}],box:rect(x,y,w,h),clip:"auto",clipPath:"none",
      maskImage:"none",overflowX:"visible",overflowY:"visible"})
  }
  getBoundingClientRect(){return this.box}
  getAttribute(k){return this.dataset[k.slice(5)]}
  checkVisibility(){return this.visible}
  closest(){return this.private?this:null}
  matches(q){return q===":disabled"?!!this.disabled:true}
  contains(el){return this===el||this===resultPanel&&el===again}
}
class HTMLCanvasElement extends HTMLElement {}
class HTMLButtonElement extends HTMLElement {}
const viewport=new HTMLElement(0,0,1365,768),canvas=new HTMLCanvasElement(.33,0,1365.33,768);
const data=canvas.dataset={round:"1",accepted:"2",presses:"3",forwarded:"3",cancels:"1",
  hits:"2",picks:"1",drops:"1",ready:"1",pending:"0",done:"0",selected:"0"};
canvas.parentElement=canvas.parentNode=viewport;canvas.width=1280;canvas.height=720;
const guide=new HTMLElement(525,670,300,28),restart=new HTMLButtonElement(1160,20,125,60);
const clipper=new HTMLElement(500,670,400,12),resultPanel=new HTMLElement(1010,200,300,300);
const again=new HTMLButtonElement(1100,390,95,48);
const nextChapter=new HTMLButtonElement(1080,300,120,48);
const design=new HTMLButtonElement(930,610,210,54);
design.hidden=true;design.visible=false;
const lookup={surface:canvas,guide,restart,result:resultPanel,again,viewport,
  nextChapter,confirmDesign:design};
resultPanel.hidden=true;
function win(){data.done="1";resultPanel.hidden=false;guide.visible=false}
let covered=null,duplicate=null,canvasCount=1;
const getComputedStyle=el=>el;
const document={
  querySelectorAll(q){
    if(q==="canvas")return Array(canvasCount).fill(canvas);
    const name=q.slice(1);
    return Array(duplicate===name?2:1).fill(lookup[name])
  },
  elementFromPoint(x,y){
    for(const el of [restart,again,design,nextChapter,canvas]){
      const b=el.box;
      if(x===b.left+b.width/2&&y===b.top+b.height/2)return el===covered?null:el
    }
  },
  createRange(){
    let el;
    return {selectNodeContents(n){el=n.owner},getClientRects(){
      const b=el.box;
      return el.ink?[rect(b.left+1,b.top+1,b.width+(el.clipInk?10:-2),b.height-2)]:[]
    }}
  }
};
let clock=0,raf,timer,due,observer,records=[],paused=false,hook=()=>{},stamp=i=>i,delta=20;
const performance={now:()=>clock};
class MutationObserver {
  constructor(){observer=this}
  observe(){}
  takeRecords(){return records.splice(0)}
  disconnect(){observer=null}
}
function attr(attributeName,oldValue){
  records.push({type:"attributes",target:canvas,attributeName,oldValue})
}
function requestAnimationFrame(fn){raf=fn;return 7}
function cancelAnimationFrame(){raf=null}
function setTimeout(fn,ms){timer=fn;due=clock+ms;return 8}
function clearTimeout(){timer=null}
function pump(){
  let i=0;
  while(timer||raf){
    if(++i>5000)throw Error("unbounded");
    if(paused||clock+delta>due){clock=due;timer();break}
    clock+=delta;hook(i);
    const cb=raf;raf=null;cb(stamp(i))
  }
  if(observer||timer||raf)throw Error("leaked observer")
}
"""


if __name__ == "__main__":
    unittest.main()
