"""Observe one quiet thermal round from the isolated browser world."""

CODES = frozenset({
    "COOLING_START", "COOLING_READOUT", "COOLING_UNSTABLE", "COOLING_TIMEOUT",
})
_FLAGS = ("sameRound", "crossed", "cooled")
_FIELDS = frozenset(("elapsedMs", "frames", *_FLAGS))


def valid(row, *, floor=False, resume=False) -> bool:
    """Only a successful observation is a receipt. Nothing here grants acceptance."""
    if type(floor) is not bool or type(resume) is not bool:
        return False
    if resume:
        if not floor or type(row) is not dict or row.get("resume") is not True:
            return False
        row = {k: v for k, v in row.items() if k != "resume"}
    if floor:
        if type(row) is not dict or row.get("floor") is not True:
            return False
        row = {k: v for k, v in row.items() if k != "floor"}
    return (type(row) is dict and row.keys() == _FIELDS and all(type(k) is str for k in row)
            and all(row[k] is True for k in _FLAGS)
            and type(row["elapsedMs"]) is int
            and (150 if floor else 1) <= row["elapsedMs"] <= (95000 if floor else 35000)
            and type(row["frames"]) is int and (3 if floor else 2) <= row["frames"] <= 16384)


def valid_takeover(row, *, ceiling=False) -> bool:
    """Require both the natural decline and its one-shot, trusted press witness."""
    flags = ("descending", "twoBelow", "interior", "trusted", "captured")
    if type(ceiling) is not bool:
        return False
    if ceiling:
        flags += ("headroom",)
    return (type(row) is dict and row.keys() == _FIELDS | {*flags, "downMs"}
            and valid({k: row[k] for k in _FIELDS}) and row["frames"] >= 3
            and all(row[k] is True for k in flags)
            and type(row["downMs"]) is int
            and row["elapsedMs"] <= row["downMs"] <= min(35000, row["elapsedMs"] + 1000))


def expression(*, floor=False, takeover=False, goal=None, ceiling=False) -> str:
    """Pass unchanged to Runtime.evaluate with awaitPromise and returnByValue."""
    if type(ceiling) is not bool or (ceiling and (takeover is not True or goal != 68)):
        raise ValueError("COOLING_START")
    if takeover or goal is not None:
        if floor or takeover is not True or type(goal) is not int or not 64 <= goal <= 74:
            raise ValueError("COOLING_START")
        code = _WATCH.replace("const takeover=false,goal=null", f"const takeover=true,goal={goal}")
        return code.replace("const ceiling=false", "const ceiling=true") if ceiling else code
    return _WATCH.replace("const floor=false", "const floor=true") if floor else _WATCH


_WATCH = r"""(async()=>{
  "use strict";
  const floor=false,limit=floor?95000:35000;
  const takeover=false,goal=null;
  const ceiling=false;
  const initial="COOLING_START",unstable="COOLING_UNSTABLE";
  const readout="COOLING_READOUT",timeout="COOLING_TIMEOUT";
  const check=(ok,code=unstable)=>{if(!ok)throw code};
  const issue=e=>e===initial||e===readout?e:unstable;
  const ids=["surface","instrument","reading","actual","idle","state"];
  function lookup(id){
    const items=document.querySelectorAll("#"+id),el=items[0];
    check(items.length===1&&el instanceof HTMLElement&&el.isConnected&&
      !el.isContentEditable&&!el.closest(
        'input,textarea,select,[role=textbox i],[role=searchbox i],[data-private]'));
    return el
  }
  function numeric(data,key){
    const raw=data[key],n=Number(raw);
    check(Object.hasOwn(data,key)&&Number.isFinite(n)&&String(n)===raw,readout);
    return n
  }
  function visible(node,text){
    check(!node.hidden&&node.checkVisibility({opacityProperty:true,visibilityProperty:true}),
      readout);
    if(!text)return;
    check(!node.children.length&&node.innerText===text,readout);
    const range=document.createRange();
    range.selectNodeContents(node);
    const rects=range.getClientRects(),b=rects[0];
    check(rects.length===1&&b.width>0&&b.height>0&&b.left>=0&&b.top>=0&&
      b.right<=innerWidth&&b.bottom<=innerHeight&&
      document.elementFromPoint(b.left+b.width/2,b.top+b.height/2)===node,readout)
  }
  try{
    const nodes=ids.map(lookup),[canvas,panel,reading,actual,idle,state]=nodes;
    check(canvas instanceof HTMLCanvasElement&&reading instanceof HTMLOutputElement);
    function sample(){
      if(typeof globalThis.statusForDesktop==="function"){
        const s=globalThis.statusForDesktop();
        check(s.ready&&!s.denied&&!s.privateInput)
      }
      check(!document.hidden&&ids.every((id,i)=>lookup(id)===nodes[i])&&
        [reading,actual,idle,state].every(el=>panel.contains(el)));
      const d=canvas.dataset;
      check(!Object.hasOwn(d,"ready"));
      const round=numeric(d,"round"),presses=numeric(d,"presses"),hits=numeric(d,"hits");
      check([round,presses,hits].every(Number.isSafeInteger)&&round>0&&
        presses>=hits&&hits>=0,readout);
      const target=numeric(d,"setpoint"),now=numeric(d,"actual"),rest=numeric(d,"rest");
      check([target,now].every(n=>n>=28-1e-8&&n<=92+1e-8)&&rest>=0,readout);
      visible(canvas);visible(panel);visible(state);
      visible(reading,String(Number(target.toFixed(1))));
      visible(actual,now.toFixed(1));
      visible(idle,String(Math.min(10,Math.floor(rest))));
      return {round,presses,hits,target,now,rest}
    }
    const first=sample();
    check(first.rest<10&&[first.target,first.now].every(x=>x>=64&&x<=74),initial);
    if(takeover)check(Math.abs(first.target-goal)<=.004&&Math.abs(first.now-goal)<=.6,initial);
    // Use the sealed hot integer, never a rounded display or a lagging first
    // sample. Even the low edge of the final ±0.6 band now requires warming.
    const twoBelow=row=>row.now<=goal-2&&row.target<=goal-2;
    return await new Promise(resolve=>{
      const start=performance.now(),events=new AbortController();
      let observer,timer,raf,finished=false,frames=0,calls=0,stamp=-1;
      let previous=start,rest=first.rest;
      let settledAt=null,settledFrame=null,terminal=null;
      let phase=0,fall=null,latest=null,gate=null,aim=null,pointer=null,downMs=null,writes=0;
      const atFloor=row=>row.target===28&&Math.abs(row.now-28)<.05&&
        row.now.toFixed(1)==="28.0"&&row.rest>=10;
      function stop(value){
        if(finished)return;
        finished=true;
        events.abort();
        observer?.disconnect();
        clearTimeout(timer);
        cancelAnimationFrame(raf);
        if(terminal)delete globalThis.desktopCoolingFloor;
        if(takeover)delete globalThis.desktopCoolingTakeover;
        resolve(value)
      }
      // Keep the original six elements and the input guard alive through the
      // single PNG. Success requires both isolated checks around that PNG.
      function retain(wait){
        clearTimeout(timer);
        timer=setTimeout(()=>stop(unstable),30000);
        let before=false;
        terminal=after=>{
          try{
            changed(observer.takeRecords());
            check(!finished&&typeof after==="boolean"&&after===before);
            const row=sample();
            check(row.round===first.round&&row.presses===first.presses&&row.hits===first.hits&&
              atFloor(row)&&row.rest>=rest);
            rest=row.rest;
            before=true;
            if(after)stop(true);
            return true
          }catch{stop(unstable);return false}
        };
        globalThis.desktopCoolingFloor=terminal;
        resolve({...wait,floor:true})
      }
      function changed(records){
        try{
          for(const r of records){
            // Only the surface bridge's two ordered writes are expected on
            // the trusted press. Keep the same observer alive through the PNG.
            if(takeover&&phase===3&&r.type==="attributes"&&r.target===canvas&&
               writes<2&&r.attributeName===["data-presses","data-hits"][writes]){
              writes++;
              continue
            }
            if(r.type==="attributes")return stop(unstable);
            for(const old of r.removedNodes)
              if(nodes.some(n=>old.contains(n)))return stop(unstable)
          }
        }catch{return stop(unstable)}
      }
      function interior(row){
        check(row.round===first.round&&row.presses===first.presses&&row.hits===first.hits&&
          row.rest>=rest&&row.rest>=10&&first.now-row.now>=1&&first.target-row.target>=1&&
          twoBelow(row)&&row.target>=(ceiling?52:29)&&row.now>=29);
        if(latest)check(row.target<=latest.target&&row.now<=latest.now);
        rest=row.rest;latest=row
      }
      function pending(){
        changed(observer.takeRecords());
        check(!finished);
        const clock=performance.now();
        check(clock>=previous&&clock-start<=limit&&clock-start-gate.elapsedMs<=1000);
        previous=clock;
        interior(sample());
        return Math.floor(clock-start)
      }
      function open(wait){
        phase=1;gate=wait;
        globalThis.desktopCoolingTakeover=(op,x,y)=>{
          try{
            if(op==="arm"){
              check(phase===1&&Number.isInteger(x)&&Number.isInteger(y)&&
                document.elementFromPoint(x,y)===canvas);
              pending();
              aim={x,y};phase=2;return true
            }
            check((op==="before"&&phase===3)||(op==="after"&&phase===4));
            changed(observer.takeRecords());
            check(!finished&&writes===2&&canvas.hasPointerCapture(pointer));
            const row=sample();
            check(row.round===first.round&&row.presses===first.presses+1&&row.hits===first.hits+1);
            // Both sides of the first down screenshot precede the next move.
            // Going straight to the ceiling on press alone is not a second pull.
            if(ceiling)check(row.target>=52&&row.target<=goal-2);
            if(phase===3){phase=4;return true}
            stop(true);
            return {...gate,downMs,descending:true,twoBelow:true,interior:true,
              trusted:true,captured:true,...(ceiling?{headroom:true}:{})}
          }catch{stop(unstable);return false}
        };
        resolve(wait)
      }
      function input(e){
        if(!e.isTrusted||(e.type==="blur"&&e.target!==window))return;
        if(!takeover||phase!==2||e.type!=="pointerdown")return stop(unstable);
        try{
          check(e.isPrimary&&e.pointerType==="mouse"&&e.target===canvas&&
            e.button===0&&e.buttons===1&&e.clientX===aim.x&&e.clientY===aim.y&&
            !e.ctrlKey&&!e.metaKey&&!e.altKey&&!e.shiftKey);
          // Window capture precedes the canvas listener. At this instant the
          // original counters must still hold, both raw readings above floor.
          downMs=pending();
          pointer=e.pointerId;phase=3;
          cancelAnimationFrame(raf);
          clearTimeout(timer);
          timer=setTimeout(()=>stop(unstable),30000)
        }catch{stop(unstable)}
      }
      function frame(t){
        if(finished||phase>=3)return;
        try{
          changed(observer.takeRecords());
          if(finished)return;
          const row=sample(),clock=performance.now(),elapsed=clock-start;
          check(Number.isFinite(t)&&t>=0&&t>=stamp&&Number.isFinite(clock)&&clock>=previous);
          if(elapsed>limit)return stop(timeout);
          previous=clock;
          if(t!==stamp){stamp=t;frames++}
          check(first.round===row.round&&first.presses===row.presses&&first.hits===row.hits&&
            row.rest>=rest);
          rest=row.rest;
          // A capped label is not a clock. Require an actual crossing, as well
          // as enough wall time for the initial remainder of the idle window.
          if(rest>=10&&first.now-row.now>=1&&(!takeover||twoBelow(row))&&
              frames>=2&&elapsed>=1&&
              elapsed>=(10-first.rest)*1000){
            const wait={elapsedMs:Math.floor(elapsed),frames,
              sameRound:true,crossed:true,cooled:true};
            if(takeover){
              interior(row);
              if(!fall)fall={...row,frames};
              else if(!gate&&frames>fall.frames&&fall.now-row.now>=.05&&
                      fall.target-row.target>=.05)open(wait)
            }else if(!floor)return stop(wait);
            else if(atFloor(row)){
              if(settledAt===null){settledAt=clock;settledFrame=frames}
              if(frames-settledFrame>=2&&clock-settledAt>=150)return retain(wait)
            }else settledAt=null
          }else if(fall)return stop(unstable);
          if(++calls>=16384)return stop(timeout);
          raf=requestAnimationFrame(frame)
        }catch(e){stop(issue(e))}
      }
      try{
        check(Number.isFinite(start)&&start>=0);
        observer=new MutationObserver(changed);
        for(const n of nodes){
          observer.observe(n,{attributes:true,childList:true,
            attributeFilter:["id","data-private","data-presses","data-round","data-hits",
              "data-ready"]});
          for(let p=n.parentNode;p;p=p.parentNode)
            if(!nodes.includes(p))observer.observe(p,{childList:true})
        }
        for(const type of ["pointerdown","pointerup","pointercancel","keydown","keyup",
            "wheel","click","pagehide","visibilitychange","blur",
            ...(takeover?["lostpointercapture","resize"]:[])]){
          window.addEventListener(type,input,{capture:true,passive:true,signal:events.signal})
        }
        timer=setTimeout(()=>stop(timeout),limit);
        raf=requestAnimationFrame(frame)
      }catch(e){stop(issue(e))}
    })
  }catch(e){return issue(e)}
})()"""
