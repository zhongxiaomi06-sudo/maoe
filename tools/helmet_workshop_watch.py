"""Read-only, isolated-world checks for the free-play workshop."""

_MODES = ("sample", "travel", "work")
_COUNTS = ("round", "accepted", "presses", "forwarded", "cancels", "hits", "picks", "drops")
_FLAGS = ("ready", "done", "selected", "pending")
_NUMERIC = (*_COUNTS, "elapsedMs", "frames")
_FIELDS = frozenset((*_NUMERIC, *_FLAGS))


def travel_ms(context=None):
    """Allow for a slow renderer across two chapters, never fewer camera frames."""
    return 48000 if context == "second" else 30000


def valid(row, mode, context=None):
    """Verify a single anonymous observation. Cross-step checks belong to the route."""
    if context is not None and (type(context) is not str or context != "second"):
        return False
    fields = _FIELDS | {"second", "confirming", "stitches", "craft"} if context else _FIELDS
    if (type(mode) is not str or mode not in _MODES
            or type(row) is not dict or row.keys() != fields
            or any(type(k) is not str for k in row)
            or any(type(row[k]) is not bool for k in _FLAGS)
            or any(type(row[k]) is not int or not 0 <= row[k] < 2**53 for k in _NUMERIC)):
        return False
    if (not row["ready"] or row["round"] < 1
            or row["presses"] != row["forwarded"]
            or row["hits"] + row["cancels"] > row["forwarded"]
            or row["hits"] != row["picks"] + row["drops"]
            or row["accepted"] > row["hits"]
            or (row["selected"] and not row["picks"])
            or (row["done"] and (row["selected"] or row["pending"]))):
        return False
    if context and (type(row["second"]) is not bool or type(row["confirming"]) is not bool
                    or type(row["craft"]) is not int or not 0 <= row["craft"] <= 6
                    or (not row["second"] and row["craft"])
                    or type(row["stitches"]) is not int or not 0 <= row["stitches"] <= 8
                    or (not row["second"] and (row["confirming"] or row["stitches"]))
                    or (row["second"] and (row["round"] < 2 or
                                           (row["done"] and row["stitches"] != 8)))
                    or (row["confirming"] and (row["pending"] or row["done"]
                                               or row["selected"] or row["stitches"]))):
        return False
    ms, frames = row["elapsedMs"], row["frames"]
    if mode == "sample":
        return ms == frames == 0
    if mode == "travel":
        return 3500 <= ms <= travel_ms(context) and 90 <= frames <= 4096
    return not row["pending"] and ms <= 6000 and frames <= 4096 and (frames > 0 or ms == 0)


def expression(mode, context=None) -> str:
    """Return one fixed async expression for a new isolated-world evaluation."""
    if type(mode) is not str or mode not in _MODES:
        raise ValueError("WORKSHOP_MODE")
    if context is not None and (type(context) is not str or context != "second"):
        raise ValueError("WORKSHOP_MODE")
    return (_WATCH.replace("__MODE__", mode)
            .replace("__TRAVEL_MS__", str(travel_ms(context)))
            .replace("__COUNT__", ',"stitches","craft"' if context else "")
            .replace("__FLAGS__", ',"second","confirming"' if context else "")
            .replace("__INSPECT__", _SECOND if context else "")
            .replace("__ATTRS__", ',"data-second","data-confirming"' if context else ""))


_SECOND = r"""
    check(row.craft<=6&&(row.second||!row.craft)&&row.stitches<=8&&
      (row.second?row.round>=2&&(!row.done||row.stitches===8):
      !row.confirming&&!row.stitches)&&
      (!row.confirming||(!row.pending&&!row.done&&!row.selected&&!row.stitches)),state);
    const confirm=element("confirmDesign",HTMLButtonElement);
    if(row.confirming){
      label(confirm,true);
      const c=confirm.getBoundingClientRect(),x=b.left+b.width/2,y=b.top+b.height/2;
      check(x<c.left||x>=c.right||y<c.top||y>=c.bottom)
    }else check(confirm.hidden&&
      !confirm.checkVisibility({opacityProperty:true,visibilityProperty:true}));
    if(row.done&&!row.second)label(element("nextChapter",HTMLButtonElement),true);"""


_WATCH = r"""(async()=>{
  "use strict";
  const mode="__MODE__",travel=mode==="travel",limit=travel?__TRAVEL_MS__:6000;
  const counts=["round","accepted","presses","forwarded","cancels","hits","picks","drops"__COUNT__];
  const flags=["ready","done","selected","pending"__FLAGS__];
  const layout="WORKSHOP_LAYOUT",state="WORKSHOP_STATE",unstable="WORKSHOP_UNSTABLE";
  const timeout="WORKSHOP_TIMEOUT";
  const check=(ok,code=layout)=>{if(!ok)throw code};
  const issue=e=>e===layout||e===state?e:unstable;
  function element(id,kind=HTMLElement){
    const nodes=document.querySelectorAll("#"+id),el=nodes[0];
    check(nodes.length===1&&el instanceof kind&&el.isConnected&&!el.closest("[data-private]"));
    return el
  }
  function inside(b,x,y,w,h){
    return b.width>0&&b.height>0&&b.left>=x-1&&b.top>=y-1&&
      b.right<=x+w+1&&b.bottom<=y+h+1
  }
  function visible(el){
    const b=el.getBoundingClientRect();
    check(!el.hidden&&el.checkVisibility({opacityProperty:true,visibilityProperty:true})&&
      inside(b,0,0,innerWidth,innerHeight));
    for(let a=el;a;a=a.parentElement){
      const s=getComputedStyle(a);
      check(s.clipPath==="none"&&s.clip==="auto"&&s.maskImage==="none"&&
        (!s.webkitMaskBoxImageSource||s.webkitMaskBoxImageSource==="none"));
      if(a===el||a===document.body||a===document.documentElement)continue;
      const r=a.getBoundingClientRect(),left=r.left+a.clientLeft,top=r.top+a.clientTop;
      if(s.overflowX!=="visible")check(b.left>=left-1&&b.right<=left+a.clientWidth+1);
      if(s.overflowY!=="visible")check(b.top>=top-1&&b.bottom<=top+a.clientHeight+1)
    }
    return b
  }
  function hit(el,b){
    const point=document.elementFromPoint(b.left+b.width/2,b.top+b.height/2);
    check(point===el||el.contains(point))
  }
  function label(el,button){
    const b=visible(el);
    check(el.scrollWidth<=el.clientWidth+1&&el.scrollHeight<=el.clientHeight+1);
    // Measure the rendered glyphs only. Never fetch the underlying string.
    const range=document.createRange();
    let ink=false;
    for(const child of el.childNodes){
      if(child.nodeType!==3)continue;
      range.selectNodeContents(child);
      for(const r of range.getClientRects()){
        if(!r.width||!r.height)continue;
        check(inside(r,b.left,b.top,b.width,b.height));
        ink=true
      }
    }
    check(ink);
    if(button){check(!el.matches(":disabled"));hit(el,b)}
  }
  function inspect(node){
    check(element("surface",HTMLCanvasElement)===node&&
      document.querySelectorAll("canvas").length===1&&node.width>0&&node.height>0&&
      node.parentElement===element("viewport")&&node.matches("main#viewport>canvas#surface"));
    const b=visible(node),w=Math.min(innerWidth,innerHeight*16/9),h=w*9/16;
    check(Math.abs(b.width-w)<=1&&Math.abs(b.height-h)<=1&&Math.abs(b.width-b.height*16/9)<=1&&
      Math.abs(b.left+b.width/2-innerWidth/2)<=1&&Math.abs(b.top+b.height/2-innerHeight/2)<=1);
    hit(node,b);
    const row={};
    for(const k of counts){
      const raw=node.dataset[k];
      check(Object.hasOwn(node.dataset,k)&&/^(0|[1-9][0-9]{0,15})$/.test(raw)&&
        Number.isSafeInteger(Number(raw)),state);
      row[k]=Number(raw)
    }
    for(const k of flags){
      const raw=node.dataset[k];
      check(Object.hasOwn(node.dataset,k)&&(raw==="0"||raw==="1"),state);
      row[k]=raw==="1"
    }
    check(row.ready&&row.round>0&&row.presses===row.forwarded&&
      row.hits+row.cancels<=row.forwarded&&row.hits===row.picks+row.drops&&
      row.accepted<=row.hits&&(!row.selected||row.picks>0)&&
      (!row.done||(!row.selected&&!row.pending)),state);
    label(element("restart",HTMLButtonElement),true);
    const result=element("result"),guide=element("guide"),again=element("again",HTMLButtonElement);
    check(result.hidden!==row.done&&result.contains(again));
    // The result panel replaces the footer, which deliberately ignores pointers.
    if(row.done){visible(result);label(again,true)}
    else label(guide,false);__INSPECT__
    return {...row,frames:0,elapsedMs:0}
  }
  try{
    const node=element("surface",HTMLCanvasElement),first=inspect(node);
    if(mode==="sample"||(!travel&&!first.pending))return first;
    return await new Promise(resolve=>{
      let observer,timer,raf,finished=false,lastStamp=-1,frames=0,calls=0;
      const start=performance.now();
      let last=start;
      function stop(value){
        if(finished)return;
        finished=true;
        observer?.disconnect();
        clearTimeout(timer);
        cancelAnimationFrame(raf);
        resolve(value)
      }
      function detect(records){
        for(const r of records){
          if(r.type==="childList"){
            for(const old of r.removedNodes)if(old.contains(node))return stop(unstable)
          }else if(r.target===node&&r.oldValue!==node.getAttribute(r.attributeName)){
            return stop(unstable)
          }
        }
      }
      function frame(stamp){
        if(finished)return;
        try{
          detect(observer.takeRecords());
          if(finished)return;
          const now=performance.now(),elapsed=now-start;
          check(Number.isFinite(now)&&now>=last&&Number.isFinite(stamp)&&stamp>=0&&
            stamp>=lastStamp,unstable);
          if(elapsed>limit)return stop(timeout);
          last=now;
          if(stamp!==lastStamp){lastStamp=stamp;frames++}
          const row=inspect(node);
          check(counts.every(k=>row[k]===first[k]),unstable);
          if(travel?elapsed>=3500&&frames>=90:!row.pending)
            return stop({...row,elapsedMs:Math.floor(elapsed),frames});
          if(++calls>=4096)return stop(timeout);
          raf=requestAnimationFrame(frame)
        }catch(e){stop(issue(e))}
      }
      try{
        check(Number.isFinite(start)&&start>=0,unstable);
        observer=new MutationObserver(detect);
        observer.observe(node,{attributes:true,attributeOldValue:true,
          attributeFilter:["id","data-private","data-ready"__ATTRS__,...counts.map(k=>"data-"+k)]});
        for(let a=node.parentNode;a;a=a.parentNode)observer.observe(a,{childList:true});
        timer=setTimeout(()=>stop(timeout),limit);
        raf=requestAnimationFrame(frame)
      }catch(e){stop(issue(e))}
    })
  }catch(e){return issue(e)}
})()"""
