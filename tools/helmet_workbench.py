"""Player-driven canvas bridge, separate from the sealed route observer."""

import json

import helmet_touch
import helmet_workshop


def _common(start, stop):
    """Share the touch adapter's exact device, rectangle and input protocols."""
    source = helmet_touch._ADAPTER
    if source.count(start) != 1 or source.count(stop) != 1:
        raise ValueError("WORKBENCH")
    left, right = source.index(start), source.index(stop)
    if left >= right:
        raise ValueError("WORKBENCH")
    return source[left:right]


def adapter(options) -> bytes:
    helmet_workshop.validate(options)
    config = json.dumps(options, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return (
        ';(()=>{\n  "use strict";\n  const config=' + config + ";\n"
        + helmet_workshop.WORKSHOP + "\n" + _LIFETIME
        + _common("  function bind(owner,key,linked=false)", "  function publish(run)")
        + _common("  function touch(event)", "  function finish(run,event)")
        + _CANVAS
    ).encode("ascii")


_LIFETIME = r"""
  const life=new AbortController();
  const raf=window.requestAnimationFrame.bind(window),caf=window.cancelAnimationFrame.bind(window);
  let current=null,round=0,phase="INIT",game,viewport,guide,result,restart,again,feedback;
  let nextChapter,design,confirmDesign,stitches,needle;
  const guard=ok=>{if(!ok)throw Error("WORKBENCH")};
  const active=run=>current===run&&!run.closing&&!life.signal.aborted;
  function shutdown(){
    life.abort();
    try{release()}finally{game?.close()}
  }
  function fail(){
    if(life.signal.aborted)return;
    const at=phase;
    try{shutdown()}catch{}
    if(result)result.hidden=true;
    if(feedback)feedback.textContent="\u573a\u666f\u6682\u4e0d\u53ef\u7528\uff0c\u8bf7\u5237\u65b0";
    console.error("MAOE_STAGE_"+at)
  }
  function safe(fn){
    if(life.signal.aborted)return;
    try{fn()}catch{fail()}
  }
  function listen(node,name,fn,run){
    node.addEventListener(name,e=>{
      if(e.isTrusted&&(!run||active(run)))safe(()=>{phase="INPUT";fn(e)})
    },{signal:run?run.events.signal:life.signal})
  }
  function report(run){
    const data=run.canvas.dataset;
    for(const k of ["round","presses","forwarded","cancels","picks","drops","accepted"])
      data[k]=String(run[k]);
    data.hits=String(run.picks+run.drops);
    data.ready=run.started?"1":"0"
  }
  function publish(view){
    const run=current;
    if(!run||!active(run))return;
    guard(typeof view.text==="string");
    const data=run.canvas.dataset;
    data.selected=view.selected==null?"0":"1";
    data.pending=view.pending==null?"0":"1";
    data.done=view.done?"1":"0";
    run.done=view.done;
    guide.textContent=view.text;
    feedback.textContent="";
    result.hidden=!run.done;
    if(config.felt){
      const z=config.felt;
      document.body.dataset.chapter=view.second?"2":"1";
      data.second=view.second?"1":"0";
      data.stitches=String(view.stitches);
      const c=config.transition.collect,packed=config.transition.pack.packedPlace;
      const item=view.state[z.material],product=view.state[z.product];
      // A new reference or an accepted drop does not establish where it landed.
      data.craft=String(!view.second||!item[c.exists]?0:
        item[c.place]===z.shop?1:item[c.place]===packed?2:
        item[c.place]!==z.mat?7:!product[c.exists]?3:
        product[c.place]===z.studio?4:product[c.place]===packed?5:
        product[c.place]===z.worn?6:7);
      data.confirming=view.confirming?"1":"0";
      run.confirming=view.confirming;
      nextChapter.hidden=!run.done||view.second;
      design.hidden=confirmDesign.hidden=!view.confirming;
      needle.hidden=!view.second||view.done||!view.state[z.started]||view.confirming;
      stitches.textContent=String(view.stitches)+" / 8";
      needle.querySelectorAll("i").forEach((el,i)=>el.classList.toggle("on",i<view.stitches));
      if(view.confirming)confirmDesign.focus({preventScroll:true});
    }
    if(run.done){
      finish(run,null);
      (nextChapter&&!nextChapter.hidden?nextChapter:again).focus({preventScroll:true})
    }
  }
  function startScene(run){
    if(!run.ready||!run.handle)return;
    phase="HANDLE";
    game.start(run.handle);
    run.started=true;
    report(run)
  }
  function callbacks(run){
    const t=config.transition,c=t.collect,p=t.parcel;
    const known=new Set([t.pickId,t.next.pickId,p.doorId,t.pack.returnId,c.itemId,
      t.cut.nextId,p.item,c.pickId,p.stockId,t.prep.toolId,c.targetId,t.home.targetId,
      t.prep.place,t.vessel.nextId,t.cook.nextId]);
    const z=config.felt;
    if(z)for(const id of [z.shopDoor,z.studioDoor,z.material,z.product,z.stockId,
      z.designId,z.toolId,z.mat,z.character])known.add(id);
    function receive(drop,args){
      // Accept one synchronous scene hit on a genuine matching release only.
      const end=run.end;
      if(!active(run)||!end)return;
      if(end.received){end.duplicate=true;return}
      end.received=true;
      guard(args.length===(drop?2:1));
      for(const id of args)
        guard(Number.isFinite(id)||(typeof id==="string"&&id.trim().length>0&&id.length<=128));
      // A stationary move may still produce a scene drop. Never reinterpret
      // it as a click or route an unrelated scene marker to the state engine.
      if(drop===end.dragged&&args.every(id=>known.has(id)))end.hit=args
    }
    return {
      [config.ready](...args){
        if(!active(run))return;
        if(args.length||run.ready){
          run.invalid=true;
          if(run.handle)fail();
          return
        }
        run.ready=true;
        clearTimeout(run.deadline);
        safe(()=>startScene(run))
      },
      [config.pick](...args){receive(false,args)},
      [config.drop](...args){receive(true,args)}
    }
  }
"""

_CANVAS = r"""
  function finish(run,event,dragged=false){
    const drag=run.drag;
    if(!drag)return;
    run.drag=null;
    const id=drag.point.identifier,c=run.canvas;
    try{
      if(!event){
        run.cancels++;
        send(run,"touchcancel",drag.point,true);
        report(run);
        return
      }
      const end=run.end={dragged,received:false,duplicate:false,hit:null};
      try{send(run,"touchend",touch(event),true)}
      finally{run.end=null}
      guard(!end.duplicate);
      if(!active(run)||run.done)return;
      phase="TRANSITION";
      let ok=false;
      if(end.hit){
        if(end.dragged){run.drops++;ok=game.drop(...end.hit)}
        else{run.picks++;ok=game.pick(...end.hit)}
        if(ok)run.accepted++
      }
      feedback.textContent=ok?"":"\u8bf7\u6309\u63d0\u793a\u518d\u8bd5\u4e00\u6b21";
      report(run)
    }finally{
      if(c.hasPointerCapture(id))c.releasePointerCapture(id)
    }
  }
  function cancel(){
    const run=current;
    if(!run||!active(run)||!run.started||run.done)return;
    finish(run,null);
    game.cancel();
    feedback.textContent=""
  }
  function release(){
    const run=current;
    if(!run||run.closing)return;
    phase="DISPOSE";
    run.closing=true;
    run.events.abort();
    clearTimeout(run.deadline);
    for(const id of run.frames)caf(id);
    run.frames.clear();
    try{finish(run,null)}
    finally{
      current=null;
      run.canvas.dataset.ready="0";
      run.dispose?.()
    }
  }
  function pointers(run){
    const c=run.canvas;
    const matches=e=>run.drag?.point.identifier===e.pointerId;
    function moved(){
      const box=rect(run);
      return ["left","top","width","height"].some(k=>box[k]!==run.drag.box[k])
    }
    listen(c,"pointerdown",e=>{
      if(!run.started||run.done||run.confirming||run.drag||
          !e.isPrimary||e.button!==0||e.buttons!==1)return;
      const point=touch(e),box=rect(run);
      c.setPointerCapture(e.pointerId);
      guard(c.hasPointerCapture(e.pointerId));
      run.drag={point,start:point,box,moved:false};
      run.presses++;run.forwarded++;
      feedback.textContent="";
      report(run);
      send(run,"touchstart",point)
    },run);
    listen(c,"pointermove",e=>{
      if(!matches(e))return;
      if(!e.isPrimary||e.buttons!==1||moved())return cancel();
      const d=run.drag;
      d.point=touch(e);
      if(Math.hypot(e.clientX-d.start.clientX,e.clientY-d.start.clientY)>=6)d.moved=true;
      send(run,"touchmove",d.point)
    },run);
    listen(c,"pointerup",e=>{
      if(!matches(e))return;
      if(!e.isPrimary||e.button!==0||e.buttons!==0||moved())return cancel();
      const d=run.drag;
      const far=Math.hypot(e.clientX-d.start.clientX,e.clientY-d.start.clientY)>12;
      if(far&&!d.moved)return cancel();
      finish(run,e,far)
    },run);
    for(const type of ["pointercancel","lostpointercapture"])
      listen(c,type,e=>{if(matches(e))cancel()},run);
    listen(c,"webglcontextlost",()=>{phase="CONTEXT_LOST";fail()},run);
    const watch=()=>{
      if(run.drag&&moved())cancel();
      frame(run,watch)
    };
    frame(run,watch)
  }
  function mount(canvas){
    phase="INIT";
    const run=current={canvas,events:new AbortController(),frames:new Set(),round:++round,
      presses:0,forwarded:0,picks:0,drops:0,cancels:0,accepted:0,started:false,done:false};
    report(run);
    result.hidden=true;
    guide.textContent=feedback.textContent="";
    canvas.width=config.width;
    canvas.height=config.height;
    Object.defineProperties(canvas,{
      requestAnimationFrame:{value:fn=>frame(run,fn)},
      cancelAnimationFrame:{value:id=>{if(run.frames.delete(id))caf(id)}},
      createImage:{value:()=>new Image()}
    });
    const enter=bind(globalThis.MAOEScene,config.entry,true);
    const {state,hint}=game.view();
    phase="ENTRY";
    const handle=enter(environment(run),{node:canvas,...rect(run)},state,hint,callbacks(run));
    phase="HANDLE";
    run.dispose=bind(handle,config.dispose);
    run.forward=bind(handle,config.forward);
    guard(!run.invalid);
    run.handle=handle;
    pointers(run);
    if(run.ready)startScene(run);
    else run.deadline=setTimeout(()=>{
      if(active(run)&&!run.ready){phase="TIMEOUT";fail()}
    },5000)
  }
  function replay(advance=false){
    const old=current.canvas;
    release();
    if(advance===true)guard(game.advanceChapter());
    else game.restart();
    guard(old.parentElement===viewport);
    const next=document.createElement("canvas");
    next.id="surface";
    if(config.felt)next.setAttribute("aria-label",old.getAttribute("aria-label"));
    old.replaceWith(next);
    mount(next)
  }
  function start(){
    const key=Symbol.for("maoe.desktop.surface");
    if(Object.hasOwn(document,key))return;
    Object.defineProperty(document,key,{value:true});
    const el=id=>document.getElementById(id);
    viewport=el("viewport");restart=el("restart");again=el("again");
    guide=el("guide");result=el("result");feedback=el("feedback");
    const canvas=el("surface");
    guard([viewport,guide,result,feedback].every(n=>n instanceof HTMLElement)&&
      restart instanceof HTMLButtonElement&&again instanceof HTMLButtonElement&&
      canvas instanceof HTMLCanvasElement&&canvas.parentElement===viewport);
    guard(Object.hasOwn(globalThis,"MAOECore")&&Object.hasOwn(globalThis,"MAOEScene"));
    game=makeWorkshop(config,globalThis.MAOECore,publish);
    if(config.felt){
      nextChapter=el("nextChapter");confirmDesign=el("confirmDesign");
      design=el("design");stitches=el("stitches");needle=el("needle");
      guard(nextChapter instanceof HTMLButtonElement&&confirmDesign instanceof HTMLButtonElement&&
        [design,needle,stitches].every(n=>n instanceof HTMLElement));
      listen(nextChapter,"click",()=>{
        if(current.done&&!nextChapter.hidden)replay(true)
      });
      listen(confirmDesign,"click",()=>{
        if(current.confirming&&!confirmDesign.hidden)guard(game.confirm())
      });
    }
    listen(restart,"click",()=>replay());
    listen(again,"click",()=>{if(current.done)replay()});
    listen(window,"blur",cancel);
    listen(window,"resize",cancel);
    listen(window,"keydown",e=>{
      if(e.key==="Escape"&&!e.repeat&&!e.isComposing)cancel()
    });
    listen(document,"visibilitychange",()=>{if(document.hidden)cancel()});
    listen(window,"pagehide",e=>{if(e.persisted)cancel();else shutdown()});
    listen(window,"error",fail);
    listen(window,"unhandledrejection",fail);
    mount(canvas)
  }
  if(document.readyState==="loading")
    document.addEventListener("DOMContentLoaded",()=>safe(start),{once:true});
  else safe(start)
})();
"""
