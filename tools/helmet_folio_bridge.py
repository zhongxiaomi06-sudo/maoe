"""Fixed adapter for an isolated collection constructor. It never scores a drop."""

import json

PROMPTS = ("还差两样东西。", "还差最后一样。", "三样东西都齐了。")


def style():
    """No selectors from the original page or feedback transforms on hit targets."""
    return b"""
#stage>div{position:absolute;inset:0;pointer-events:none}
#stage img{
  display:block;pointer-events:none;width:100%;height:auto;user-select:none;
  -webkit-user-drag:none;
}
#stage>[data-folio-zone="back"]>img{height:100%;object-fit:cover;object-position:50% 38%}
#stage [data-folio-piece]{
  position:absolute;line-height:0;transform-origin:50% 50%;
  transform:translate(-50%,-50%) rotate(var(--folio-angle)) scale(var(--folio-size));
}
#stage [data-folio-piece][role="button"]{
  cursor:grab;pointer-events:auto;touch-action:none;
  filter:drop-shadow(0 3px 4px #351c1438);
}
#stage [data-folio-piece][role="button"]:active{cursor:grabbing}
#stage [data-folio-piece][role="button"]:focus-visible{
  outline:2px solid #ffec9b;outline-offset:3px;
}
#stage [data-folio-piece][data-folio-held]{
  opacity:.48;cursor:default;pointer-events:none;
}
#stage>[data-folio-zone="meter"]{
  inset:auto;left:50%;top:13.6%;transform:translate(-50%,-50%);z-index:10;
  display:flex;justify-content:center;align-items:center;gap:8px;pointer-events:none;
}
#stage [data-folio-zone="meter"] i{
  display:block;width:12px;height:12px;border:1px solid #fff3c1;
  border-radius:50%;background:#442d1d96;box-shadow:0 1px 4px #2e241990;
}
#stage [data-folio-zone="meter"] i[data-folio-lit]{
  background:#ffda73;box-shadow:0 0 10px #ffd668,0 1px 3px #583306;
}
#stage>[data-folio-zone="light"]{
  background:radial-gradient(ellipse at 54% 28%,#fff1b526,transparent 63%);
}
#stage>[data-folio-zone="grain"]{
  background-size:cover;mix-blend-mode:multiply;opacity:.13;
}
#stage>[data-folio-zone="edge"]{
  background:radial-gradient(ellipse at 50% 45%,transparent 56%,#542b1538 106%);
}
#stage>i[data-folio-firefly]{
  position:absolute;z-index:11;width:5px;height:5px;border-radius:50%;pointer-events:none;
  background:#fff4b4;box-shadow:0 0 6px 2px #ffcf64cd;
  animation:folio-glow .54s ease-out both;
}
@keyframes folio-glow{
  from{opacity:0}25%{opacity:1}to{opacity:0;transform:translate(var(--fx),var(--fy))}
}
@media(prefers-reduced-motion:reduce){#stage>i[data-folio-firefly]{display:none}}
#ready{
  pointer-events:none;position:absolute;top:6px;left:calc(50% - 4px);width:8px;height:8px;
  background:#f1d896;clip-path:polygon(50% 0,100% 50%,50% 100%,0 50%);
}
"""


def script():
    """Append after cfg, makeRounds, pointerSession and the verified __maoeMount."""
    return br"""
;(function(){
  "use strict";
  const by=id=>document.getElementById(id);
  const root=by("stage"),button=by("restart"),finished=by("finished"),count=by("count");
  const instruction=by("instruction"),owner=makeRounds(),life=new AbortController();
  const [turn,zoom,lock]=cfg.style;
  const rows=cfg.images,images=new Map();
  const prompts=[cfg.words[2],...__FOLIO_PROGRESS__];
  let closed=false;
  function check(ok){if(!ok)throw Error("FOLIO_STATE")}
  function preserve(value){
    if(value&&typeof value==="object"){
      for(const child of Object.values(value))preserve(child);
      Object.freeze(value);
    }
  }
  preserve(cfg.chapter);
  function stop(){
    if(closed)return;
    closed=true;
    life.abort();
    button.disabled=true;
    finished.hidden=true;
    try{owner.close()}finally{root.replaceChildren()}
  }
  function fail(code){
    if(closed)return;
    try{stop()}finally{finished.hidden=true;instruction.textContent=code}
  }
  function node(tag,klass){
    check(tag==="div"||tag==="i");
    const el=document.createElement(tag);
    if(klass)el.className=klass;
    return el;
  }
  function round(){
    const lease=owner.begin();
    const ctx=Object.freeze({[cfg.ctx[0]]:cfg.chapter,[cfg.ctx[1]]:root});
    const ready=node("i"),index=new WeakMap(),audio=Object.create(null);
    const heard=[0,0],lights=[];
    let slots,dots,observer,arrivals,activeDrop=null,scheduled=false,firing=false,completed=false;
    ready.id="ready";
    ready.setAttribute("aria-hidden","true");
    finished.hidden=true;
    button.disabled=true;
    root.inert=true;
    root.replaceChildren();
    lease.own(()=>{ready.remove();root.replaceChildren()});
    function image(key,klass,alt){
      check(lease.active()&&images.has(key));
      const {img,i}=images.get(key);
      const result=img.cloneNode(false);
      result.draggable=false;
      if(klass)result.className=klass;
      result.alt=typeof alt==="string"?alt:"";
      index.set(result,i);
      return result;
    }
    cfg.sound.forEach((method,i)=>{
      audio[method]=()=>{if(lease.active())heard[i]++};
    });
    function particles(){
      return {[cfg.fx](kind,x,y){
        if(!lease.active()||!Number.isFinite(x)||!Number.isFinite(y))return;
        const box=root.getBoundingClientRect();
        const left=Math.max(0,Math.min(box.width,x-box.left));
        const top=Math.max(0,Math.min(box.height,y-box.top));
        for(const [dx,dy] of [[-23,-29],[14,-31],[27,-10],[-12,-42],[7,-15],[-20,-7]]){
          const el=node("i");
          el.setAttribute("data-folio-firefly","");
          el.style.left=left+"px";el.style.top=top+"px";
          el.style.setProperty("--fx",dx+"px");el.style.setProperty("--fy",dy+"px");
          el.addEventListener("animationend",()=>el.remove(),{once:true});
          if(lights.length>=24)lights.shift().remove();
          lights.push(el);
          root.append(el);
        }
      }};
    }
    function zone(el,value){el.setAttribute("data-folio-zone",value)}
    function place(el,img){
      check(el.tagName==="DIV"&&img.parentElement===el&&index.has(img));
      const raw=el.style.getPropertyValue(turn).trim();
      const suffix=raw&&Number.isFinite(Number(raw))?" * 1deg":"";
      const angle="var("+turn+","+(suffix?"0":"0deg")+")";
      el.style.setProperty("--folio-angle",suffix?"calc("+angle+suffix+")":angle);
      el.style.setProperty("--folio-size","var("+zoom+",1)");
      el.setAttribute("data-folio-piece","");
    }
    function layout(){
      const layers=Array.from(root.children);
      const drags=Array.from(root.querySelectorAll('[role="button"]'));
      check(drags.length===3);
      const mid=drags[0].parentElement;
      check(layers.includes(mid)&&drags.every(d=>d.parentElement===mid));
      const only=list=>{check(list.length===1);return list[0]};
      const meter=only(layers.filter(el=>el.querySelectorAll("i").length===3));
      dots=Array.from(meter.querySelectorAll("i"));
      const art=el=>Array.from(el.querySelectorAll("img"),img=>index.get(img));
      const front=only(layers.filter(el=>[6,7,8].every(i=>art(el).includes(i))));
      const back=only(layers.filter(el=>el!==meter&&el!==front&&el!==mid&&
        el.children.length===1&&el.children[0].tagName==="IMG"&&index.get(el.children[0])<6));
      const mainArt=art(mid);
      check(new Set([back,mid,front,meter]).size===4&&mainArt.length===5);
      check([0,1,2,3,4,5].every(i=>mainArt.includes(i)||art(back).includes(i)));
      zone(back,"back");zone(mid,"mid");zone(front,"front");zone(meter,"meter");
      for(const layer of [mid,front]){
        for(const img of layer.querySelectorAll("img")){
          const el=img.parentElement;
          check(el.parentElement===layer);
          place(el,img);
        }
      }
      const atmosphere=layers.filter(el=>![back,mid,front,meter].includes(el)&&
        !el.children.length&&el.tagName==="DIV").slice(-3);
      if(atmosphere.length===3){
        atmosphere.forEach((el,i)=>zone(el,["light","grain","edge"][i]));
        atmosphere[1].style.backgroundImage='url("'+rows[9][1]+'")';
      }
      // Changes made during a release are consumed synchronously. An extra
      // asynchronous arrival cannot borrow that release.
      arrivals=new MutationObserver(unexpected);
      arrivals.observe(mid,{childList:true});
      lease.own(()=>arrivals.disconnect());
      slots=drags.map((el,i)=>{
        check(el.hasAttribute("data-folio-piece"));
        const label=el.getAttribute("aria-label")||"";
        if(!label||/^a[0-5](?:\.(?:png|webp))?$/.test(label))
          el.setAttribute("aria-label","\u6536\u96c6\u7269 "+(i+1)+" / 3");
        const img=only(Array.from(el.querySelectorAll("img")));
        check(index.get(img)<6&&read(el)!==cfg.lockValue);
        return {el,img,mid,before:read(el),held:false,clone:null};
      });
      return [back,mid,front].flatMap(layer=>Array.from(layer.querySelectorAll("img")));
    }
    function read(el){return Object.hasOwn(el.dataset,lock)?el.dataset[lock]:null}
    function unexpected(records){
      if(lease.active()&&records.length)fail("FOLIO_STATE");
    }
    function refresh(){
      check(lease.active()&&root.isConnected&&by("stage")===root&&
        observer.takeRecords().length===0&&arrivals.takeRecords().length===0);
      let n=0;
      for(const slot of slots){
        check(root.contains(slot.el)&&slot.el.parentElement===slot.mid&&
          slot.img.parentElement===slot.el&&read(slot.el)===(slot.held?cfg.lockValue:slot.before));
        if(slot.clone)check(slot.clone.parentElement===slot.mid&&
          slot.copy.parentElement===slot.clone);
        if(slot.held)n++;
      }
      count.textContent=n+" / 3";
      if(instruction.textContent!==prompts[n])instruction.textContent=prompts[n];
      dots.forEach((dot,i)=>dot.toggleAttribute("data-folio-lit",i<n));
      return n;
    }
    function complete(value){
      if(!lease.active())return;
      check(firing&&!completed&&value===ctx&&refresh()===3);
      completed=true;
    }
    function schedule(fn,delay){
      if(!lease.active())return;
      try{
        check(activeDrop&&activeDrop.before===2&&!activeDrop.finish&&!scheduled&&
          delay===620&&typeof fn==="function"&&read(activeDrop.slot.el)===cfg.lockValue);
        activeDrop.finish=fn;
      }catch{fail("FOLIO_STATE")}
    }
    function arm(fn){
      scheduled=true;
      lease.after(620,()=>{
        try{
          check(refresh()===3);
          firing=true;
          fn();
          check(completed&&refresh()===3);
          finished.hidden=false;
        }catch{if(lease.active())fail("FOLIO_STATE")}finally{firing=false}
      });
    }
    function receive(el,commit){
      return (box,travel)=>{
        if(!lease.active())return;
        try{
          const slot=slots.find(s=>s.el===el);
          check(!activeDrop&&!root.inert&&slot&&!slot.held&&!scheduled);
          const drop={slot,before:refresh(),finish:null};
          activeDrop=drop;
          try{commit(box,travel)}finally{activeDrop=null}
          if(!lease.active())return;
          const writes=observer.takeRecords(),changes=arrivals.takeRecords();
          if(!writes.length){
            check(!changes.length&&!drop.finish&&refresh()===drop.before);
            return;
          }
          check(writes.length===1&&writes[0].target===el&&
            writes[0].oldValue===slot.before&&read(el)===cfg.lockValue);
          check((drop.before===2)===!!drop.finish);
          check(changes.length===1||(!cfg.requireArrival&&!changes.length));
          if(changes.length){
            const [change]=changes;
            check(change.target===slot.mid&&change.addedNodes.length===1&&!change.removedNodes?.length);
            const copy=change.addedNodes[0];
            check(copy.parentElement===slot.mid&&copy.nodeType===1&&!copy.hasAttribute("role"));
            const imgs=copy.querySelectorAll("img");
            check(imgs.length===1&&index.get(imgs[0])===index.get(slot.img));
            place(copy,imgs[0]);
            slot.clone=copy;slot.copy=imgs[0];
          }
          slot.held=true;
          el.setAttribute("data-folio-held","");
          el.setAttribute("aria-disabled","true");
          el.tabIndex=-1;
          check(refresh()===drop.before+1);
          if(drop.finish)arm(drop.finish);
        }catch{if(lease.active())fail("FOLIO_STATE")}
      };
    }
    // The constructor registers handlers while its layers are still detached.
    // Keep the original arguments, then install on the very same three nodes.
    const waiting=new Map();
    let accepting=true;
    function queue(el,install,commit,capture){
      check(accepting&&lease.active()&&!waiting.has(el)&&waiting.size<3&&capture===true);
      check(typeof install==="function"&&typeof commit==="function");
      let dispose=null,closed=false;
      waiting.set(el,()=>{
        check(!closed&&!dispose&&el.isConnected&&root.contains(el));
        dispose=pointerSession(el,install,receive(el,commit),capture);
        check(typeof dispose==="function");
      });
      return ()=>{
        if(closed)return;
        closed=true;
        if(dispose)dispose();
      };
    }
    __maoeMount(node,image,particles,audio,complete,schedule,queue,lease.own)(ctx);
    accepting=false;
    const artwork=layout();
    check(waiting.size===3&&slots.every(s=>waiting.has(s.el)&&s.el.isConnected));
    for(const attach of waiting.values())attach();
    waiting.clear();
    observer=new MutationObserver(unexpected);
    lease.own(()=>observer.disconnect());
    const attr="data-"+lock.replace(/[A-Z]/g,ch=>"-"+ch.toLowerCase());
    for(const {el} of slots){
      observer.observe(el,{attributes:true,attributeOldValue:true,attributeFilter:[attr]});
    }
    check(refresh()===0);
    const visibleImages=Array.from(root.querySelectorAll("img"));
    Promise.all(visibleImages.map(img=>img.decode())).then(()=>{
      if(!lease.active())return;
      const visible=el=>{
        const box=el.getBoundingClientRect();
        return box.width>0&&box.height>0;
      };
      check(visible(root)&&artwork.every(visible)&&slots.every(s=>visible(s.el)));
      root.inert=false;
      button.disabled=false;
      document.body.append(ready);
    }).catch(()=>{if(lease.active())fail("FOLIO_MOUNT")});
  }
  function restart(){
    if(!closed)try{round()}catch{fail("FOLIO_MOUNT")}
  }
  window.addEventListener("pagehide",stop,{signal:life.signal});
  button.addEventListener("click",event=>{
    if(event.isTrusted&&!button.disabled)restart();
  },{signal:life.signal});
  button.disabled=true;
  [by("title"),by("copy"),instruction,finished].forEach((el,i)=>el.textContent=cfg.words[i]);
  Promise.resolve().then(()=>{
    check(rows.length===10);
    return Promise.all(rows.map(([key,path],i)=>{
      check(!images.has(key)&&typeof path==="string");
      check(/^(?:\.\/)?[\w.-]+(?:\/[\w.-]+)*$/.test(path));
      check(!path.split("/").includes(".."));
      const img=document.createElement("img");
      images.set(key,{img,i});
      img.src=path;
      return img.decode();
    }));
  }).then(restart,()=>fail("FOLIO_LOAD"));
})();
""".replace(b"__FOLIO_PROGRESS__", json.dumps(PROMPTS, ensure_ascii=True).encode("ascii"))
