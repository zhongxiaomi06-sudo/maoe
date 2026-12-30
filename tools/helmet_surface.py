"""A fixed desktop canvas adapter for an explicitly bound, synchronous scene."""

import json
import re

_HANDLERS = ("down", "move", "up", "cancel", "dispose", "read")
_IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,63}")
_RESERVED = {
    "__proto__", "prototype", "constructor", "__defineGetter__", "__defineSetter__",
    "__lookupGetter__", "__lookupSetter__", "hasOwnProperty", "isPrototypeOf",
    "propertyIsEnumerable", "toLocaleString", "toString", "valueOf", "then",
    "caller", "callee", "arguments", "call", "apply", "bind", "__esModule", "default",
}


def validate(options):
    """Only names and logical dimensions may vary. No expressions or call paths."""
    if (
        type(options) is not dict
        or set(options) - {"thermal", "nudge"} != {"width", "height", "entry", "access", *_HANDLERS}
        or any(type(k) is not str for k in options)
        or any(type(options[k]) is not int or not 240 <= options[k] <= 1920
               for k in ("width", "height"))
        or options["width"] * options["height"] > 2_073_600
        or type(options["access"]) is not str
        or options["access"] not in ("method", "getter")
        or any(type(options[k]) is not str or not _IDENT.fullmatch(options[k])
               or options[k] in _RESERVED for k in ("entry", *_HANDLERS))
        or len({options[k] for k in _HANDLERS}) != len(_HANDLERS)
    ):
        raise ValueError("SURFACE")
    if "nudge" in options:
        import helmet_thermal_keys

        if "thermal" not in options:
            raise ValueError("THERMAL_KEYS")
        helmet_thermal_keys.validate(options["nudge"])
    if "thermal" in options:
        ports = options["thermal"]
        if (
            options["access"] != "method" or options["width"] * 844 != options["height"] * 390
            or type(ports) is not dict or set(ports) != {"actual", "state", "idle"}
            or any(type(k) is not str or type(v) is not str or not _IDENT.fullmatch(v)
                   or v in _RESERVED for k, v in ports.items())
            or len(set(ports.values())) != 3
            or not set(ports.values()).isdisjoint(options[k] for k in ("entry", *_HANDLERS))
        ):
            raise ValueError("SURFACE")


def script(options) -> bytes:
    validate(options)
    config = json.dumps(options, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    adapter = _ADAPTER
    if "thermal" in options:
        import helmet_thermal
        adapter = helmet_thermal.instrument(adapter)
        if "nudge" in options:
            import helmet_thermal_keys

            anchor = "    pointers(run);"
            adapter = adapter.replace(anchor, anchor+helmet_thermal_keys.script(options["nudge"]))
    return adapter.replace("__CONFIG__", config).encode("ascii")


_ADAPTER = r""";(()=>{
  "use strict";
  const config=__CONFIG__, {width,height}=config;
  const guard=ok=>{if(!ok)throw Error("SURFACE")};
  const raf=window.requestAnimationFrame.bind(window);
  const caf=window.cancelAnimationFrame.bind(window);
  const life=new AbortController();
  let current=null, round=0, failed=false;
  let viewport, restart, reading, phase="INIT";

  function hide(){
    if(reading){reading.hidden=true;reading.textContent=""}
  }
  function fail(){
    if(failed)return;
    const at=phase;
    failed=true;
    life.abort();
    try{release()}catch{}
    hide();
    console.error("MAOE_STAGE_"+at)
  }
  function safe(fn){
    if(failed||life.signal.aborted)return;
    try{fn()}catch{fail()}
  }
  function listen(target,type,fn,run){
    target.addEventListener(type,e=>{
      if(e.isTrusted&&(!run||current===run))safe(()=>{
        phase="INPUT";
        fn(e)
      })
    },{signal:run?run.events.signal:life.signal})
  }
  // Never fall back to a prototype or invoke a property accessor as a method.
  function bind(owner,name,getter=false){
    const desc=Object.getOwnPropertyDescriptor(owner,name);
    const fn=getter?desc?.get:desc?.value;
    guard(typeof fn==="function"&&Object.getPrototypeOf(fn)===Function.prototype);
    return (...args)=>{
      const result=Reflect.apply(fn,owner,args);
      guard(result==null||typeof result!=="object"||!("then" in result));
      return result
    }
  }
  function finish(run,commit){
    const drag=run.drag;
    if(!drag)return;
    run.drag=null;
    try{if(commit)run.up();else run.cancel()}
    finally{
      if(run.canvas.hasPointerCapture(drag.id))run.canvas.releasePointerCapture(drag.id)
    }
  }
  function release(){
    phase="DISPOSE";
    const run=current;
    if(!run)return;
    current=null;
    run.events.abort();
    clearTimeout(run.deadline);
    for(const id of run.frames)caf(id);
    run.frames.clear();
    // Even a failed drag cancellation must not skip either disposal.
    try{finish(run,false)}
    finally{
      try{run.disposeScene?.()}
      finally{run.disposeNamespace?.()}
    }
  }
  function frame(run,callback){
    if(current!==run)return 0;
    guard(typeof callback==="function");
    const id=raf(time=>{
      run.frames.delete(id);
      if(current===run)safe(()=>{
        phase="FRAME";
        Reflect.apply(callback,window,[time])
      })
    });
    run.frames.add(id);
    return id
  }
  function rect(run){
    guard(run.canvas.parentElement===viewport&&viewport.isConnected);
    const box=run.canvas.getBoundingClientRect();
    guard(box.width>0&&box.height>0);
    return box
  }
  function moved(run){
    const box=rect(run);
    return ["left","top","width","height"].some(k=>run.drag.box[k]!==box[k])
  }
  function point(e,box){
    const x=(e.clientX-box.left)*width/box.width;
    const y=(e.clientY-box.top)*height/box.height;
    guard(Number.isFinite(x)&&Number.isFinite(y));
    return [x,y]
  }
  function pointers(run){
    const c=run.canvas;
    listen(c,"pointerdown",e=>{
      if(!e.isPrimary||e.button!==0||e.buttons!==1||run.drag)return;
      const box=rect(run);
      c.dataset.presses=String(++run.presses);
      const hit=run.down(...point(e,box));
      guard(typeof hit==="boolean");
      if(!hit)return;
      c.dataset.hits=String(++run.hits);
      run.drag={id:e.pointerId,box};
      c.setPointerCapture(e.pointerId);
      guard(c.hasPointerCapture(e.pointerId))
    },run);
    listen(c,"pointermove",e=>{
      if(run.drag?.id!==e.pointerId)return;
      if(!e.isPrimary||e.buttons!==1||moved(run))return finish(run,false);
      run.move(...point(e,run.drag.box))
    },run);
    listen(c,"pointerup",e=>{
      if(run.drag?.id===e.pointerId)
        finish(run,e.isPrimary&&e.button===0&&e.buttons===0&&!moved(run))
    },run);
    for(const type of ["pointercancel","lostpointercapture"])
      listen(c,type,e=>{if(run.drag?.id===e.pointerId)finish(run,false)},run);
    listen(c,"webglcontextlost",()=>{phase="CONTEXT_LOST";fail()},run)
  }
  function sample(run){
    phase="READING";
    if(current!==run)return;
    if(run.drag&&moved(run))finish(run,false);
    const value=run.read();
    if(value!=null||run.ready){
      guard(Number.isFinite(value));
      if(!run.ready){
        run.ready=true;
        clearTimeout(run.deadline)
      }
      const text=String(value);
      if(reading.textContent!==text)reading.textContent=text;
      reading.hidden=false
    }
    frame(run,()=>sample(run))
  }
  function mount(canvas){
    phase="INIT";
    const run={canvas,events:new AbortController(),frames:new Set(),drag:null,
      presses:0,hits:0,ready:false};
    current=run;
    canvas.dataset.round=String(++round);
    canvas.dataset.presses="0";
    canvas.dataset.hits="0";
    const pixelRatio=window.devicePixelRatio;
    guard(Number.isFinite(pixelRatio)&&pixelRatio>0);
    canvas.width=width;
    canvas.height=height;
    // Keep native getContext and leave all rendering options to the module.
    Object.defineProperties(canvas,{
      requestAnimationFrame:{value:fn=>frame(run,fn)},
      cancelAnimationFrame:{value:id=>{if(run.frames.delete(id))caf(id)}},
      createImage:{value:()=>new Image()}
    });
    rect(run);
    const info=()=>({pixelRatio,windowWidth:width,windowHeight:height,
      screenWidth:width,screenHeight:height});
    const api={getWindowInfo:info,getSystemInfoSync:info};
    const displaySize={width,height,left:0,top:0};
    const scenes=globalThis.MAOEScene;
    guard(Object.hasOwn(globalThis,"MAOEFactory")&&Object.hasOwn(globalThis,"MAOEScene")&&
      Object.hasOwn(scenes,config.entry));
    // The static linker exposes named scene exports through own live getters.
    const entry=scenes[config.entry];
    guard(typeof entry==="function"&&Object.getPrototypeOf(entry)===Function.prototype);
    phase="FACTORY";
    const namespace=globalThis.MAOEFactory(canvas,{api,displaySize});
    phase="FACTORY_DISPOSE";
    run.disposeNamespace=bind(namespace,"dispose");
    const bounds={node:canvas,width,height,left:0,top:0,pixelRatio};
    phase="ENTRY";
    const control=Reflect.apply(entry,scenes,[namespace,bounds]);
    phase="HANDLE";
    run.disposeScene=bind(control,config.dispose);
    run.down=bind(control,config.down);
    run.move=bind(control,config.move);
    run.up=bind(control,config.up);
    run.cancel=bind(control,config.cancel);
    run.read=bind(control,config.read,config.access==="getter");
    pointers(run);
    run.deadline=setTimeout(()=>{if(current===run&&!run.ready){phase="TIMEOUT";fail()}},5000);
    frame(run,()=>sample(run))
  }
  function start(){
    const key=Symbol.for("maoe.desktop.surface");
    if(Object.hasOwn(document,key))return;
    Object.defineProperty(document,key,{value:true});
    viewport=document.getElementById("viewport");
    restart=document.getElementById("restart");
    reading=document.getElementById("reading");
    const canvas=document.getElementById("surface");
    guard(viewport instanceof HTMLElement&&restart instanceof HTMLButtonElement&&
      reading instanceof HTMLOutputElement&&canvas instanceof HTMLCanvasElement&&
      canvas.parentElement===viewport);
    hide();
    listen(restart,"click",()=>{
      const old=current.canvas;
      hide();
      release();
      guard(old.parentElement===viewport);
      const next=document.createElement("canvas");
      next.id="surface";
      old.replaceWith(next);
      mount(next)
    });
    const cancel=()=>{if(current)finish(current,false)};
    listen(window,"blur",cancel);
    listen(window,"resize",cancel);
    listen(document,"visibilitychange",()=>{if(document.hidden)cancel()});
    listen(window,"pagehide",()=>{
      life.abort();
      hide();
      release()
    });
    listen(window,"error",fail);
    listen(window,"unhandledrejection",fail);
    mount(canvas)
  }
  if(document.readyState==="loading")
    document.addEventListener("DOMContentLoaded",()=>safe(start),{once:true});
  else safe(start)
})();
"""
