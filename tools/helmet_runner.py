"""Local input bridge for the linked jump engine with an optional pinned drawing callback."""

import json

import helmet_jump as jump


def validate(plan, hold_ms):
    jump.validate(plan)
    if (set(plan) != jump._FIELDS or type(hold_ms) is not int or not 0 < hold_ms < 2**31):
        raise ValueError("JUMP_PLAN")


def script(plan, hold_ms, *, illustrated=False) -> bytes:
    """Call after loading the pinned modules. Release duration >= hold_ms requests LONG."""
    validate(plan, hold_ms)
    bindings = json.dumps(plan, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    source = _MOUNT.replace("__HOLD_MS__", str(hold_ms))
    if illustrated:
        # Keep the diagnostic bridge byte-for-byte stable. A separate process
        # pins the drawing entry and exposes it only inside this page.
        draw = _DRAW.replace("__HOLD_MS__", str(hold_ms))
        markers = ("function report(key,tags){", "hold=queued=null;",
                   "hold={id,start:e.timeStamp};", "prior=now;")
        if any(source.count(s) != 1 for s in markers):
            raise ValueError("ATLAS_RUNNER")
        source = source.replace(markers[0], draw + markers[0])
        source = source.replace(markers[1], markers[1]+"pressure();")
        source = source.replace(markers[2], markers[2]+"beginCue();pressure();")
        source = source.replace(markers[3], "contact(jump,land,now.ground>=0);"+markers[3])
        source = source.replace("report(null,[]);", "report(null,[]);paint();")
        marker = "if(active())raf=window.requestAnimationFrame(tick);"
        if source.count(marker) != 2:
            raise ValueError("ATLAS_RUNNER")
        source = source.replace(marker, "if(!closed)paint();"+marker, 1)
    setup = jump._compose("24", source)
    return (
        ';(()=>{"use strict";if("MAOERunner" in globalThis)throw Error("JUMP_BINDING");\n'
        + 'const mount=(' + setup + ')(' + bindings + ');\n'
        + 'Object.defineProperty(globalThis,"MAOERunner",{value:Object.freeze({mount})});})();\n'
    ).encode("ascii")


_DRAW = r"""
          const brush=surface.getContext("2d");
          const layer=own(globalThis,"MAOEDrawing");
          const badge=document.getElementById("pressure");
          const cues=["jumpHint","airHold","chargeWait","releaseNow"].map(
            id=>document.getElementById(id));
          let initialPaint=true;
          let flight=false;
          on(surface,"blur",()=>{if(hold)cancel()});
          on(document,"focusin",e=>{if(hold&&e.target!==surface)cancel()});
          // Observe only a validated JUMP in this round. Starting in the air
          // or bouncing on a spring alone cannot qualify a later press.
          function beginCue(){
            hold.fromAir=prior.ground===-1;
            hold.fromJump=hold.fromAir&&flight;
            hold.arrived=false;
          }
          function contact(jump,land,grounded){
            if(jump)flight=true;
            if(hold&&hold.fromJump&&flight&&land&&prior.ground===-1)hold.arrived=true;
            if(grounded)flight=false;
            else if(hold)hold.arrived=false;
          }
          function cue(full){
            const active=hold?.fromAir&&prior.ground===-1?1:
              hold?.arrived&&prior.ground>=0?(full?3:2):0;
            for(let i=0;i<cues.length;i++){
              if(cues[i].hidden!==(i!==active))cues[i].hidden=i!==active;
            }
          }
          function pressure(){
            if(!hold){
              cue(false);
              if(!badge.hidden){badge.hidden=true;badge.className=""}
              return;
            }
            const elapsed=Math.max(0,performance.now()-hold.start);
            const fill=Math.min(1,elapsed/__HOLD_MS__);
            cue(fill===1);
            const label=fill===1?"\u957f\u6309":"\u77ed\u6309";
            if(!badge.hidden&&fill===1&&badge.className==="pressureLong")return;
            if(badge.hidden||badge.textContent!==label){
              badge.className=fill===1?"pressureLong":"";
              badge.textContent=label;
            }
            badge.style.setProperty("--fill",String(fill));
            if(badge.hidden)badge.hidden=false;
          }
          function paint(){
            code="ATLAS_PAINT";
            pressure();
            must(brush&&surface.width===780&&surface.height===1030);
            const before=snapshot(state);
            brush.save();
            try{
              brush.setTransform(2,0,0,2,0,0);
              // Canvas state restoration does not clear pixels or the current path.
              brush.clearRect(0,0,390,515);
              brush.beginPath();
              const returned=layer.paint(brush,state,hold!==null);
              must(returned==null||typeof returned.then!=="function");
            }finally{brush.restore()}
            must(before===snapshot(state)&&snapshot(levels)===original);
            if(initialPaint){
              // Transparent foreground is separate from the CSS sky. A
              // successfully loaded background alone cannot mark it ready.
              const pixels=brush.getImageData(0,0,surface.width,surface.height).data;
              let ink=0;
              for(let i=3;i<pixels.length&&ink<64;i+=4)if(pixels[i]>0)ink++;
              must(ink>=64);
              initialPaint=false;
            }
          }
          """


# Use the same linker, state reader and event checks as the offline probes.
# No raw state, original identifiers or caller-provided actions leave this closure.
_MOUNT = r"""
    const initial=[],labels=["JUMP","LAND","SPRING","WALL","HURT","FALL","GOAL"];
    let mounted=false;
    return function mount(surface,publish,level=1){
      if(mounted||typeof publish!=="function")throw Error("JUMP_BINDING");
      let closed=false,current=null,round=0;
      function stop(){
        const prev=current;
        current=null;
        if(prev)prev();
      }
      function close(){
        if(closed)return;
        closed=true;
        try{stop()}finally{mounted=false}
      }
      function load(number){
        if(closed)return false;
        if(!Number.isInteger(number)||number<1||number>8)throw Error("JUMP_LEVEL");
        stop();
        try{
          level=number;
          const state=fresh(levels[level-1]);
          let prior=read(state);
          const first=snapshot(state);
          code="JUMP_REPLAY";
          if(initial[level]===undefined)initial[level]=first;
          must(initial[level]===first&&snapshot(levels)===original);
          code="JUMP_INIT";
          must(level!==1||prior.ground>=0);
          const life=new AbortController(),session=++round;
          let hold=null,queued=null,frame=0,paused=document.hidden,raf=null;
          let last=performance.now(),debt=0;
          const active=()=>current===dispose;
          function cancel(){
            const id=hold?.id;
            hold=queued=null;
            if(id!=null&&surface.hasPointerCapture(id))surface.releasePointerCapture(id);
          }
          function dispose(){
            life.abort();
            if(raf!==null)window.cancelAnimationFrame(raf);
            cancel();
          }
          current=dispose;
          function report(key,tags){
            const input=key===null?null:key===p.short?"SHORT":"LONG";
            const phase=prior.status===p.playing?"PLAYING":prior.status===p.won?"WON":"FAILED";
            code="JUMP_BINDING";
            publish(Object.freeze({level,round:session,frame,phase,input,grounded:prior.ground>=0,
              x:own(state,p.x),y:own(state,p.y),
              events:Object.freeze(tags.map(tag=>labels[events.indexOf(tag)]))}));
          }
          function advance(key){
            const launch=key!==null;
""" + jump._ADVANCE + r"""            code="JUMP_EVENT";
            const harm=tags.includes(p.hurt)||tags.includes(p.fall);
            must(harm===(now.status===p.failed)&&tags.includes(p.goal)===(now.status===p.won));
            if(jump)must(launch&&prior.ground>=0&&!land&&!spring&&now.ground===-1&&now.vy<0);
            if(spring)must(now.ground===-1&&now.vy<0);
            if(land)must(now.ground>=0&&now.vy===0);
            if(now.status===p.playing)must(prior.ground!==-1||now.ground===-1||land);
            frame++;
            prior=now;
            if(now.status!==p.playing){
              code="JUMP_REPLAY";
              must(snapshot(levels)===original);
              stop();
            }
            report(key,tags);
          }
          function guarded(fn){
            return e=>{
              if(!active())return;
              code="JUMP_STATE";
              try{fn(e)}catch{close();throw Error(code)}
            };
          }
          // Accumulate milliseconds * 120. Bound a long stall to one second
          // of catch-up and never send a release to an earlier simulation tick.
          const tick=guarded(now=>{
            must(Number.isFinite(now)&&now>=0);
            if(!paused&&now>=last){
              debt+=Math.min(now-last,1000)*120;
              last=now;
              while(active()&&!paused&&debt>=1000-1e-7){
                debt=Math.max(0,debt-1000);
                const send=queued&&queued.at<=now-debt/120;
                const key=send?queued.key:null;
                if(send)queued=null;
                advance(key);
              }
            }
            if(active())raf=window.requestAnimationFrame(tick);
          });
          function on(node,name,fn){
            node.addEventListener(name,guarded(e=>{if(e.isTrusted)fn(e)}),{signal:life.signal});
          }
          function begin(e,id){
            if(paused||hold||queued||!Number.isFinite(e.timeStamp)||e.timeStamp<0)return;
            hold={id,start:e.timeStamp};
            if(id!==null)surface.setPointerCapture(id);
            e.preventDefault();
          }
          function release(e){
            const elapsed=e.timeStamp-hold.start;
            cancel();
            if(!Number.isFinite(elapsed)||elapsed<0)return;
            queued={key:elapsed>=__HOLD_MS__?p.long:p.short,at:performance.now()};
            e.preventDefault();
          }
          const mouse=e=>e.pointerType==="mouse"&&e.isPrimary&&Number.isInteger(e.pointerId);
          const match=e=>hold?.id!=null&&hold.id===e.pointerId;
          on(surface,"pointerdown",e=>{
            if(mouse(e)&&e.button===0&&e.buttons===1)begin(e,e.pointerId);
          });
          on(surface,"pointermove",e=>{
            if(match(e)&&(!mouse(e)||e.buttons!==1))cancel();
          });
          on(surface,"pointerup",e=>{
            if(match(e)){
              if(mouse(e)&&e.button===0&&e.buttons===0)release(e);else cancel();
            }
          });
          for(const name of ["lostpointercapture","pointercancel"])
            on(surface,name,e=>{if(match(e))cancel()});
          const space=e=>e.code==="Space"&&!e.isComposing&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&
            !e.shiftKey&&!e.target?.isContentEditable&&
            [surface,document.body,document.documentElement].includes(e.target);
          on(window,"keydown",e=>{
            if(e.code==="Escape")cancel();
            if(!space(e))return;
            if(e.repeat||hold||queued)e.preventDefault();else begin(e,null);
          });
          on(window,"keyup",e=>{
            if(hold?.id===null&&e.code==="Space"){
              if(space(e))release(e);else cancel();
            }
          });
          function pause(value){
            cancel();paused=value;debt=0;last=performance.now();
          }
          on(window,"blur",()=>pause(true));
          on(window,"focus",()=>pause(document.hidden));
          on(document,"visibilitychange",()=>pause(document.hidden||!document.hasFocus()));
          on(window,"pagehide",close);
          report(null,[]);
          if(active())raf=window.requestAnimationFrame(tick);
          return true;
        }catch{close();throw Error(code)}
      }
      if(!Number.isInteger(level)||level<1||level>8)throw Error("JUMP_LEVEL");
      mounted=true;
      load(level);
      return Object.freeze({restart:()=>load(level),load,close});
    };
"""
