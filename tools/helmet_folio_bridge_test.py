"""In-memory DOM, clock and collection ports. No scene source or browser."""

import subprocess
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import helmet_folio_bridge as bridge  # noqa: E402
from helmet_session import ROUNDS  # noqa: E402

NODE = TOOLS.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"

_SETUP = r"""
"use strict";
const assert=require("node:assert/strict");
const cfg={
  chapter:{chapter:0},ctx:["page","scene"],fx:"light",sound:["ting","chime"],
  lockValue:"yes",requireArrival:false,
  style:["--turn","--zoom","heldFlag"],words:["a","b <b>hi</b>","c","d"],
  images:Array.from({length:10},(_,i)=>["key"+i,"./art/image-"+i+".png"])
};
let now=0,timer=null,released=0,preloads=0,decoded=0,attached=0;
const performance={now:()=>now},settle=()=>new Promise(r=>setImmediate(r));
function setTimeout(fn,delay){
  assert.equal(timer,null);
  return timer={fn,delay};
}
function clearTimeout(handle){assert.equal(timer,handle);timer=null}
function tick(delay){now+=delay;const old=timer;timer=null;old.fn()}
const sessions=[],watchers=[],arrivals=[],requested=[];
const gates=new WeakMap(),deliveries=new WeakMap(),artIds=[5,2,1];
let behavior="";
class Element {
  constructor(tag){
    this.nodeType=1;this.tagName=tag.toUpperCase();this.parentElement=null;this.children=[];
    this.attrs=new Map();this.dataset={};this.handlers={};this.textContent="";
    this.style={
      setProperty(k,v){this[k]=v},
      getPropertyValue(k){return this[k]||""}
    };
  }
  setAttribute(k,v){this.attrs.set(k,v)}
  getAttribute(k){return this.attrs.get(k)??null}
  hasAttribute(k){return this.attrs.has(k)}
  toggleAttribute(k,show){if(show)this.setAttribute(k,"");else this.attrs.delete(k)}
  addEventListener(k,fn,opts){
    this.handlers[k]=fn;
    if(opts?.signal)opts.signal.addEventListener("abort",()=>delete this.handlers[k]);
  }
  emit(k,trusted=true){this.handlers[k]?.({isTrusted:trusted,currentTarget:this})}
  append(...children){
    for(const child of children){
      child.remove();child.parentElement=this;this.children.push(child);
    }
  }
  remove(){
    if(!this.parentElement)return;
    const parent=this.parentElement;
    parent.children=parent.children.filter(x=>x!==this);
    this.parentElement=null;
  }
  replaceChildren(){for(const el of this.children.slice())el.remove()}
  contains(item){return this===item||this.children.some(c=>c.contains(item))}
  get isConnected(){return body.contains(this)}
  *descendants(){for(const x of this.children){yield x;yield* x.descendants()}}
  querySelectorAll(query){
    return [...this.descendants()].filter(x=>query==='[role="button"]'?
      x.attrs.get("role")==="button":x.tagName===query.toUpperCase());
  }
  getBoundingClientRect(){
    return {width:behavior==="hidden"&&this.tagName==="IMG"?0:320,height:600,left:340,top:52};
  }
  cloneNode(){const c=new Element(this.tagName);c.src=this.src;c.cloned=true;return c}
  async decode(){
    assert.equal(this.tagName,"IMG");
    if(this.cloned){decoded++;return}
    requested.push(this.src);
    if(behavior==="decode"&&this.src.endsWith("-9.png"))throw Error("bad");
    await Promise.resolve();preloads++;
  }
}
class MutationObserver{
  constructor(fn){this.fn=fn;this.records=[];this.observed=[]}
  observe(el,opts){
    if(opts.childList){
      assert.deepEqual(opts,{childList:true});arrivals.push(this);this.observed.push(el);return;
    }
    if(!this.observed.length)watchers.push(this);
    assert.deepEqual(opts.attributeFilter,["data-held-flag"]);assert.ok(opts.attributeOldValue);
    this.observed.push(el);
  }
  disconnect(){this.closed=true}
  takeRecords(){return this.records.splice(0)}
  flush(){this.fn(this.takeRecords())}
}
const body=new Element("body"),window=new Element("window");
const document={
  body,createElement:tag=>new Element(tag),
  getElementById:id=>[...body.descendants()].find(el=>el.id===id)
};
const by=document.getElementById;
for(const id of ["stage","restart","title","copy","instruction","count","finished"]){
  const el=new Element("div");el.id=id;body.append(el);
}
const stage=by("stage"),button=by("restart"),feedback=by("finished");
function pointerSession(el,install,commit,capture){
  assert.ok(el.isConnected);assert.ok(sessions.length>0);
  assert.equal(capture,true);
  assert.equal(install,el.install);assert.equal(typeof commit,"function");
  assert.notEqual(commit,el.commit);
  if(behavior==="attach"&&attached===1)throw Error("synthetic");
  gates.set(el,commit);
  attached++;
  return ()=>{el.released=true;released++};
}
function __maoeMount(node,image,particles,audio,complete,schedule,session,own){
  return ctx=>{
    assert.equal(preloads,10);assert.equal(ctx.page,cfg.chapter);assert.equal(ctx.scene,stage);
    if(behavior==="forged")image("undeclared-file");
    if(behavior==="tag")node("script");
    const mid=node("div","scene"),back=node("div"),meter=node("div"),front=node("div");
    const drags=[],make=(id,layer)=>{
      const el=node("div","item"),art=image("key"+id,"art","leaf");
      el.style.setProperty("--turn",id===1?"7":"-2deg");
      el.append(art);layer.append(el);return el;
    };
    back.append(image("key4"));
    make(0,mid);make(3,mid);
    for(const id of artIds){
      const el=make(id,mid);
      if(behavior!=="roles"||id!==1)el.setAttribute("role","button");
      if(id===1)el.dataset.heldFlag="unlocked";
      if(id===5)el.dataset.heldFlag="";
      el.remove();assert.ok(!el.isConnected);
      el.install=()=>{};
      el.commit=(box,travel)=>{
        const job=deliveries.get(el);
        assert.ok(job);
        assert.equal(box,job.box);assert.equal(travel,job.travel);
        job.calls++;
        job.action();
      };
      if(behavior!=="few"||id!==1)own(session(el,el.install,el.commit,behavior!=="capture"));
      if(behavior==="twice")own(session(el,el.install,el.commit,true));
      drags.push(el);mid.append(el);
    }
    for(const id of [7,8,6])make(id,front);
    meter.append(node("i"),node("i"),node("i"));
    stage.append(back,mid,meter,front,node("div"),node("div"),node("div"),node("div"));
    sessions.push({ctx,drags,mid,back,meter,front,audio,particles:particles(stage),
      schedule,complete,make});
  };
}
function mark(i,value){
  const target=sessions.at(-1).drags[i];
  const oldValue=target.dataset.heldFlag??null;
  watchers.at(-1).records.push({target,oldValue});
  target.dataset.heldFlag=value;
}
// Stand in for the session's one validated release. Only its wrapped
// callback may invoke the simulated constructor's synchronous drop handler.
function drop(i,action,s=sessions.at(-1),expectedCalls=1){
  const el=s.drags[i],job={box:el.getBoundingClientRect(),travel:75,action,calls:0};
  deliveries.set(el,job);
  try{gates.get(el)(job.box,job.travel)}finally{deliveries.delete(el)}
  assert.equal(job.calls,expectedCalls);
}
function arrive(id){
  const s=sessions.at(-1),piece=s.make(id,s.mid);
  arrivals.at(-1).records.push({target:s.mid,addedNodes:[piece]});
  return piece;
}
function finish(s=sessions.at(-1)){s.schedule(()=>s.complete(s.ctx),620)}
function hit(i,last=false,withArt=false){
  drop(i,()=>{
    mark(i,"yes");
    if(withArt)arrive(artIds[i]);
    if(last)finish();
  });
  assert.equal(watchers.at(-1).records.length,0);
}
function firstTwo(){hit(0);hit(1)}
function lockAll(){firstTwo();hit(2,true)}
function checkFail(code){
  assert.equal(by("instruction").textContent,code);assert.ok(button.disabled);
  assert.equal(by("ready"),undefined);assert.equal(stage.children.length,0);
  assert.equal(timer,null);assert.ok(feedback.hidden);
}
"""


class FolioBridgeTest(unittest.TestCase):
    def run_js(self, test, before=""):
        program = (_SETUP + ROUNDS + before + bridge.script().decode("ascii")
                   + "\n(async()=>{await settle();\n" + test
                   + "\n})().catch(e=>{console.error(e);process.exitCode=1});")
        subprocess.run(
            [NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
            cwd=TOOLS.parent, input=program.encode("utf-8"), timeout=8, check=True,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        )

    def test_mount(self):
        self.run_js("""
          assert.equal(sessions.length,1);assert.ok(by("ready"));assert.ok(!stage.inert);
          assert.ok(!button.disabled);assert.ok(feedback.hidden);
          assert.equal(by("copy").textContent,cfg.words[1]);
          assert.equal(by("count").textContent,"0 / 3");assert.equal(attached,3);
          assert.equal(preloads,10);assert.equal(decoded,9);
          assert.deepEqual(requested,cfg.images.map(row=>row[1]));
          for(const img of stage.querySelectorAll("img"))assert.equal(img.draggable,false);
          const s=sessions[0];
          for(const k of ["meter","back","mid","front"])
            assert.equal(s[k].attrs.get("data-folio-zone"),k);
          assert.equal(s.drags[2].style["--folio-angle"],"calc(var(--turn,0) * 1deg)");
          assert.equal(s.drags[0].style["--folio-angle"],"var(--turn,0deg)");
          assert.equal(watchers[0].observed.length,3);
          s.particles.light(1,NaN,0);s.particles.light(1,1e9,-5);s.audio.ting();s.audio.chime();
          assert.equal(stage.children.filter(x=>x.hasAttribute("data-folio-firefly")).length,6);
          window.emit("pagehide");assert.equal(released,3);assert.ok(watchers[0].closed);
          assert.equal(by("ready"),undefined);assert.equal(stage.children.length,0);
        """)

    def test_incoming_piece_is_positioned_and_retired(self):
        self.run_js("""
          const s=sessions[0],obs=arrivals[0];assert.deepEqual(obs.observed,[s.mid]);
          let piece;
          drop(2,()=>{
            mark(2,"yes");piece=arrive(artIds[2]);
            assert.ok(!piece.hasAttribute("data-folio-piece"));
          });
          assert.equal(obs.records.length,0);
          assert.ok(piece.hasAttribute("data-folio-piece"));
          assert.equal(piece.style["--folio-angle"],"calc(var(--turn,0) * 1deg)");
          button.emit("click");await settle();
          assert.ok(obs.closed);assert.ok(!piece.isConnected);
          obs.fn([{addedNodes:[s.drags[0]]}]);
          assert.ok(by("ready"));assert.ok(!button.disabled);
        """)

    def test_required_arrival_and_miss(self):
        self.run_js("""
          drop(1,()=>{});
          assert.equal(by("count").textContent,"0 / 3");assert.equal(timer,null);
          hit(1,false,true);hit(0,false,true);hit(2,true,true);
          assert.equal(by("count").textContent,"3 / 3");assert.ok(feedback.hidden);
          assert.equal(arrivals[0].records.length,0);
          tick(620);assert.ok(!feedback.hidden);
        """, "cfg.requireArrival=true;")
        self.run_js("""
          drop(1,()=>mark(1,"yes"));checkFail("FOLIO_STATE");
        """, "cfg.requireArrival=true;")

    def test_wrong_or_unattributed_arrival(self):
        for case in [
            'drop(0,()=>{mark(0,"yes");arrive(artIds[1])});',
            'drop(0,()=>{mark(0,"yes");arrive(4)});',
            'drop(0,()=>{mark(0,"yes");arrive(5);arrive(5)});',
            'drop(0,()=>arrive(5));',
            'hit(0);await settle();arrive(5);arrivals[0].flush();',
        ]:
            with self.subTest(case=case):
                self.run_js(case + 'checkFail("FOLIO_STATE");')

    def test_lock_and_handoff(self):
        self.run_js("""
          assert.equal(by("instruction").textContent,cfg.words[2]);
          drop(2,()=>{});assert.equal(by("count").textContent,"0 / 3");
          hit(2);assert.equal(by("count").textContent,"1 / 3");
          assert.equal(by("instruction").textContent,"还差两样东西。");
          hit(1);assert.equal(by("count").textContent,"2 / 3");
          assert.equal(by("instruction").textContent,"还差最后一样。");
          assert.equal(timer,null);hit(0,true);assert.equal(by("count").textContent,"3 / 3");
          assert.equal(by("instruction").textContent,"三样东西都齐了。");
          assert.ok(feedback.hidden);assert.equal(timer.delay,620);tick(619);
          assert.ok(feedback.hidden);assert.equal(timer.delay,1);
          const old=timer.fn;tick(1);old();assert.ok(!feedback.hidden);
          assert.equal(feedback.textContent,"d");
          assert.equal(by("instruction").textContent,"三样东西都齐了。");
          assert.equal(timer,null);assert.equal(by("count").textContent,"3 / 3");
          assert.ok(sessions[0].meter.children.every(x=>x.hasAttribute("data-folio-lit")));
        """)

    def test_restart_cancels_and_detaches(self):
        self.run_js("""
          const first=sessions[0],obs=watchers[0];
          lockAll();const old=timer.fn;
          button.emit("click",false);assert.equal(sessions.length,1);
          button.emit("click");await settle();
          assert.equal(timer,null);assert.ok(obs.closed);assert.equal(released,3);
          assert.equal(sessions.length,2);assert.notEqual(first.ctx,sessions[1].ctx);
          assert.ok(first.drags.every(x=>x.released&&!stage.contains(x)));
          drop(0,()=>mark(0,"yes"),first,0);
          old();obs.flush();first.complete(first.ctx);finish(first);first.particles.light(2,0,0);
          assert.equal(by("count").textContent,"0 / 3");assert.ok(feedback.hidden);
          assert.equal(by("instruction").textContent,cfg.words[2]);
          assert.ok(!stage.children.some(x=>x.hasAttribute("data-folio-firefly")));
          lockAll();tick(620);assert.ok(!feedback.hidden);
          button.emit("click");await settle();assert.ok(feedback.hidden);
          assert.equal(by("count").textContent,"0 / 3");assert.equal(preloads,10);
          lockAll();const stale=timer.fn;window.emit("pagehide");stale();
          drop(1,()=>mark(1,"yes"),sessions.at(-1),0);assert.ok(feedback.hidden);
          button.emit("click");assert.equal(timer,null);assert.equal(sessions.length,3);
          assert.equal(released,9);assert.equal(stage.children.length,0);
        """)

    def test_exit_after_completion(self):
        self.run_js("""
          lockAll();tick(620);assert.ok(!feedback.hidden);
          window.emit("pagehide");assert.ok(feedback.hidden);
          assert.equal(timer,null);assert.equal(released,3);assert.equal(by("ready"),undefined);
        """)

    def test_detach_during_wait(self):
        self.run_js("""
          lockAll();stage.remove();tick(620);checkFail("FOLIO_STATE");
        """)

    def test_decode_and_shape_failures(self):
        for before in ['behavior="decode";', 'cfg.images[2][1]="../unbound.png";',
                       'cfg.images[0][1]="https://invalid.example/a";',
                       'cfg.images[2][0]=cfg.images[1][0];']:
            with self.subTest(before=before):
                self.run_js("""
                  checkFail("FOLIO_LOAD");assert.equal(sessions.length,0);
                  assert.ok(requested.every(p=>p.startsWith("./art/")));
                """, before)
        for value in ("forged", "roles", "tag", "hidden", "twice", "few", "capture", "attach"):
            with self.subTest(value=value):
                self.run_js('checkFail("FOLIO_MOUNT");assert.equal(released,attached);',
                            f'behavior="{value}";')

    def test_invalid_state_never_finishes(self):
        for case in [
            'mark(0,"yes");watchers[0].flush();',
            'drop(0,()=>mark(1,"yes"));',
            'drop(0,()=>{mark(0,"yes");mark(1,"yes")});',
            'drop(0,()=>{mark(0,"yes");mark(0,"yes")});',
            'drop(0,()=>{mark(0,"wrong");mark(0,"yes")});',
            'drop(0,()=>mark(0,"wrong"));',
            'drop(0,()=>Promise.resolve().then(()=>mark(0,"yes")));'
            'await settle();watchers[0].flush();',
            'mark(2,"new");mark(2,"unlocked");watchers[0].flush();',
            'hit(1);mark(1,"y");watchers[0].flush();',
            'drop(0,()=>{mark(0,"yes");finish()});',
            'firstTwo();drop(2,()=>mark(2,"yes"));',
            'firstTwo();drop(2,()=>{mark(2,"yes");finish();finish()});',
            'firstTwo();drop(2,()=>{mark(2,"yes");sessions[0].schedule(()=>{},621)});',
            'firstTwo();drop(2,()=>{mark(2,"yes");'
            'sessions[0].schedule(()=>sessions[0].complete({}),620)});tick(620);',
            'firstTwo();drop(2,()=>{mark(2,"yes");sessions[0].schedule(()=>{},620)});tick(620);',
            'lockAll();mark(1,"");tick(620);',
        ]:
            with self.subTest(case=case):
                self.run_js(case + 'checkFail("FOLIO_STATE");')

    def test_static_resources_and_hit_geometry(self):
        js, css = bridge.script().decode(), bridge.style().decode()
        self.assertIn('"use strict"', js)
        self.assertIn("translate(-50%,-50%) rotate(var(--folio-angle))", css)
        self.assertIn("pointer-events:auto;touch-action:none", css)
        self.assertNotIn("translate:", css)
        for forbidden in ("http:", "https:", "data:", "fetch(", "localStorage", "innerHTML",
                          "sessionStorage", "eval(", "AudioContext", "import("):
            self.assertNotIn(forbidden, js + css)


class AssembledFolioTest(unittest.TestCase):
    """Exercise the actual assembled reader using only the engine's synthetic chapter."""

    # Reuse the clock and DOM above, stopping before the stub session and constructor.
    # This test supplies browser primitives only. Neither the gesture nor its score
    # callback is provided by the test.
    DOM = _SETUP[:_SETUP.index("\nfunction pointerSession(")] + r"""
const HTMLElement=Element;
Element.prototype.ownerDocument=document;
class PointerEvent {
  constructor(type,options){Object.assign(this,{type,isTrusted:false},options)}
}
const listeners=new WeakMap(),cleanups=new WeakMap();
document.addEventListener=Element.prototype.addEventListener=function(type,fn,opts={}){
  if(!listeners.has(this))listeners.set(this,new Map());
  const map=listeners.get(this);
  if(!map.has(type))map.set(type,new Set());
  const group=map.get(type);
  group.add(fn);
  if(opts.signal){
    if(!cleanups.has(opts.signal)){
      const list=[];
      cleanups.set(opts.signal,list);
      opts.signal.addEventListener("abort",()=>list.forEach(f=>f()),{once:true});
    }
    cleanups.get(opts.signal).push(()=>group.delete(fn));
  }
};
Element.prototype.emit=function(type,event={}){
  const e=Object.assign({isTrusted:true},event,{type,currentTarget:this});
  for(const fn of listeners.get(this)?.get(type)||[])fn.call(this,e);
};
MutationObserver.prototype.observe=function(el,opts){
  const list=opts.childList?arrivals:watchers;
  if(!this.observed.length)list.push(this);
  this.observed.push(el);
  this.options=opts;
};
function notify(list,record){
  for(const obs of list){
    if(obs.closed||!obs.observed.includes(record.target))continue;
    if(record.attributeName&&!obs.options.attributeFilter.includes(record.attributeName))continue;
    obs.records.push(record);
    queueMicrotask(()=>{if(!obs.closed&&obs.records.length)obs.flush()});
  }
}
document.createElement=tag=>{
  const el=new Element(tag),classes=new Set();
  el.classList={add:s=>classes.add(s),remove:s=>classes.delete(s),contains:s=>classes.has(s)};
  el.dataset=new Proxy({},{
    set(obj,key,value){
      const oldValue=obj[key]??null;
      obj[key]=String(value);
      notify(watchers,{target:el,attributeName:"data-"+key,oldValue});
      return true;
    }
  });
  return el;
};
const append=Element.prototype.append,query=Element.prototype.querySelectorAll;
Element.prototype.append=function(...items){
  append.call(this,...items);
  notify(arrivals,{target:this,addedNodes:items,removedNodes:[]});
};
Element.prototype.appendChild=function(el){this.append(el);return el};
Element.prototype.querySelectorAll=function(q){
  if(q==="div:not([role])")return query.call(this,"div").filter(el=>!el.hasAttribute("role"));
  return query.call(this,q);
};
const captures=new Map();
Element.prototype.setPointerCapture=function(id){captures.set(id,this)};
Element.prototype.hasPointerCapture=function(id){return captures.get(id)===this};
Element.prototype.releasePointerCapture=function(id){
  assert.equal(captures.get(id),this);
  captures.delete(id);
};
// The source fixture uses percentage anchors and square 16x16 swatches.
const height=plan.height-Math.max(64,Math.min(.08*plan.height,88)),width=height*768/1376;
Element.prototype.getBoundingClientRect=function(){
  if(this.tagName==="IMG")return this.parentElement.getBoundingClientRect();
  const [dx,dy]=(this.style.translate||"0px 0px").split(" ").map(parseFloat);
  const x=plan.width/2+((parseFloat(this.style.left)||50)/100-.5)*width+dx;
  const y=plan.height/2+((parseFloat(this.style.top)||50)/100-.5)*height+dy;
  const w=this.style.width?parseFloat(this.style.width)*width/100:width;
  const h=this.style.width?w:height;
  return {left:x-w/2,right:x+w/2,top:y-h/2,bottom:y+h/2,width:w,height:h};
};
"""

    SCENARIO = r"""
;(async()=>{
  await settle();
  assert.deepEqual(requested,swatches);
  const drags=()=>stage.querySelectorAll('[role="button"]');
  const moves=plan.steps.filter(s=>s.action==="drag");
  function pointer(el,type,x,y){
    const e={pointerId:9,pointerType:"mouse",isPrimary:true,button:0,
      buttons:type==="pointerup"?0:1,clientX:x,clientY:y,composedPath:()=>[el,stage,body,window]};
    window.emit(type,e);
    el.emit(type,e);
  }
  function checkCount(n){
    assert.ok(by("ready")&&!button.disabled&&!stage.inert);
    assert.equal(by("count").textContent,n+" / 3");
    assert.equal(drags().length,3);
    assert.ok(feedback.hidden);
    const copies=drags()[0].parentElement.querySelectorAll("div:not([role])").slice(2);
    assert.deepEqual(copies.map(el=>el.querySelectorAll("img")[0].src),swatches.slice(3,3+n));
    for(const [i,el] of drags().entries()){
      assert.equal(el.dataset.locked==="yes",i<n);
      assert.equal(el.hasAttribute("data-folio-held"),i<n);
      assert.ok(!el.classList.contains("moving")&&!el.style.translate);
    }
    assert.equal(captures.size,0);
    if(n<3)assert.equal(timer,null);
  }
  function drag(i,action){
    const el=drags()[i],{x,y,toX,toY}=moves[i];
    const tx=action==="miss"?x+5:toX,ty=action==="miss"?y+5:toY;
    pointer(el,"pointerdown",x,y);
    assert.ok(el.hasPointerCapture(9)&&el.classList.contains("moving"));
    pointer(el,"pointermove",tx,ty);
    assert.ok(el.style.translate);
    if(action==="cancel"){
      let prevented=false;
      window.emit("keydown",{key:"Escape",preventDefault(){prevented=true},stopPropagation(){}});
      assert.ok(prevented);
      checkCount(0);
    }
    pointer(el,"pointerup",tx,ty);
  }
  checkCount(0);
  drag(0,"miss");checkCount(0);
  drag(0,"cancel");checkCount(0);
  const old=drags();
  for(let i=0;i<3;i++){drag(i);checkCount(i+1)}
  assert.equal(timer.delay,620);
  tick(619);assert.equal(timer.delay,1);assert.ok(feedback.hidden);
  const stale=timer.fn;
  button.emit("click");await settle();
  assert.ok(old.every(el=>!el.isConnected));
  checkCount(0);
  stale();checkCount(0);
  for(let i=0;i<3;i++){drag(i);checkCount(i+1)}
  assert.equal(timer.delay,620);
  tick(619);assert.ok(feedback.hidden);assert.equal(timer.delay,1);
  tick(1);await settle();
  assert.ok(!feedback.hidden);assert.equal(feedback.textContent,"已收齐三枚");
  assert.equal(timer,null);assert.equal(preloads,10);
  window.emit("pagehide");assert.equal(stage.children.length,0);assert.ok(feedback.hidden);
})().catch(error=>{console.error(error);process.exitCode=1});
"""

    def test_projected_reader(self):
        import json

        import helmet_collection
        import helmet_collection_fixture

        req = helmet_collection_fixture.fixture(True)
        files, _, _ = helmet_collection.assemble(req)
        swatches = [row["key"] for row in req["assets"]]
        self.assertEqual(set(files), {*swatches, "reader.js", "index.html"})
        values = ("const plan=" + json.dumps(req["plans"][0]) +
                  ",swatches=" + json.dumps(swatches) + ";\n")
        program = b"\n".join((values.encode(), self.DOM.encode(), files["reader.js"],
                              self.SCENARIO.encode()))
        subprocess.run(
            [NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
            cwd=TOOLS.parent, input=program, timeout=8, check=True,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        )


if __name__ == "__main__":
    unittest.main()
