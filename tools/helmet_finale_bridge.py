"""Fourth scene host. The original constructor owns both hit tests and all scoring."""

STYLE = """
body[data-chapter="4"] #copy{text-align:center;text-indent:0;text-wrap:balance}
body[data-chapter="4"] #stage [data-dish]{
  position:absolute;line-height:0;transform:translate(-50%,-50%)
}
body[data-chapter="4"] #stage [data-dish-light]{position:absolute;inset:0;pointer-events:none}
body[data-chapter="4"] #stage [data-finale-tool]{
  pointer-events:auto;cursor:grab;touch-action:none;user-select:none;
  filter:drop-shadow(0 4px 4px #49280736)
}
body[data-chapter="4"] #stage [data-finale-tool]:active{cursor:grabbing}
body[data-chapter="4"] #stage [data-finale-tool="sprinkle"]{
  filter:drop-shadow(0 -1px 1px #fff1bdb3) drop-shadow(1px 3px 3px #41201180)
}
body[data-chapter="4"] #stage [data-finale-tool="sprinkle"]:hover{
  filter:drop-shadow(0 0 3px #ffdf88e0) drop-shadow(1px 4px 4px #41201199)
}
body[data-chapter="4"] main>aside::after,
body[data-chapter="4"] #keyboardHint,body[data-chapter="4"] #finished{
  grid-area:5/1;align-self:center;margin:clamp(18px,3vh,32px) 0 0;
}
body[data-chapter="4"] main>aside::after,body[data-chapter="4"] #keyboardHint{
  font-size:clamp(15px,1.8vh,18px);line-height:1.85;
}
body[data-chapter="4"] main>aside::after{content:"";block-size:2lh;pointer-events:none}
body[data-chapter="4"] #keyboardHint{color:#e2ce9e;letter-spacing:.045em;white-space:pre-line}
body[data-chapter="4"] #keyboardHint span{color:#fff0c1;font-weight:600}
body[data-chapter="4"] #finished{position:static;max-width:17em;text-wrap:balance}
#stage>i[data-flake]{
  position:absolute;pointer-events:none;z-index:12;
  background:var(--tint);box-shadow:0 1px 3px #472b1766;
  aspect-ratio:.72;border-radius:65% 25%;animation:scatter .76s ease-out both;
}
@keyframes scatter{
  0%{opacity:0;transform:translate(-50%,-50%) scale(.35)}
  20%{opacity:1}
  42%{transform:translate(calc(var(--x)*.45),-24px) rotate(65deg)}
  100%{opacity:0;transform:translate(var(--x),var(--y)) rotate(185deg)}
}
@media(prefers-reduced-motion:reduce){#stage>i[data-flake]{display:none}}
"""

SCRIPT = r"""
;(function(){
  const by=id=>document.getElementById(id),root=by("stage"),button=by("restart");
  const count=by("count"),instruction=by("instruction"),finished=by("finished");
  const owner=makeRounds(),life=new AbortController(),pool=new Map(),hooks=__folioOwner92;
  const check=value=>{if(!value)throw Error("FINALE_STATE")};
  const single=nodes=>{check(nodes.length===1);return nodes[0]};
  const hint=document.createElement("p");
  hint.id="keyboardHint";
  hint.setAttribute("role","status");
  button.after(hint);
  [by("title"),by("copy"),instruction,finished].forEach((el,i)=>el.textContent=cfg.words[i]);
  function protect(obj){
    if(obj&&typeof obj==="object"){
      for(const item of Object.values(obj))protect(item);
      Object.freeze(obj);
    }
  }
  protect(cfg);
  let closed=false;
  button.disabled=true;
  function end(){
    if(closed)return;
    closed=true;
    life.abort();
    button.disabled=true;
    finished.hidden=true;
    owner.close();
    hint.remove();
    pool.clear();
    root.replaceChildren();
  }
  hooks.own(end);
  function fail(){
    if(closed)return;
    end();
    count.textContent="";
    instruction.textContent="画面载入失败，请重新打开。";
    throw Error("FINALE_STATE");
  }
  function verify(img,key){
    const [w,h]=cfg.size[cfg.images.indexOf(key)];
    check(img.complete&&img.getAttribute("src")===key&&img.naturalWidth===w&&img.naturalHeight===h);
  }
  async function preload(key){
    const img=new Image();
    img.alt="";
    img.draggable=false;
    img.src=key;
    await img.decode();
    if(!closed){
      verify(img,key);
      pool.set(key,img);
    }
  }
  function round(){
    const lease=owner.begin(),ready=document.createElement("i");
    hooks.begin(lease);
    const active=()=>lease.active()&&!closed;
    const alias="folio";
    const ctx=Object.freeze({[cfg.ctx[0]]:cfg.chapter,[cfg.ctx[1]]:root,
      [cfg.ctx[2]]:alias,[cfg.ctx[3]]:3});
    lease.own(()=>{ready.remove();root.replaceChildren()});
    ready.id="ready";
    ready.setAttribute("aria-hidden","true");
    root.inert=button.disabled=finished.hidden=true;
    instruction.textContent=cfg.words[2];
    hint.hidden=false;
    count.textContent="0 / 2";
    function tell(id,message,detail){
      const label=document.createElement("span");
      if(id)label.id=id;
      label.textContent=message;
      hint.replaceChildren(label,"\n"+detail);
    }
    tell("","先拖动右边的瓶子","在盘子上方慢慢移动");
    const waiting=[],visible=new Map(),timers=new Set();
    let mounted=false,extra=null,source=null,index=-1,stage=0;
    let ticks=0,confirmed=false,done=false,batch=null;
    let dots,unlit,seed=0;
    lease.own(()=>{for(const id of timers)clearTimeout(id);timers.clear()});
    function node(tag,klass){
      check(!mounted&&active()&&["div","i"].includes(tag)&&arguments.length<=2);
      const el=document.createElement(tag);
      if(klass)el.className=klass;
      return el;
    }
    function image(key,klass,alt){
      check(!mounted&&active()&&pool.has(key)&&!visible.has(key));
      const img=pool.get(key).cloneNode(false);
      img.alt=typeof alt==="string"?alt:"";
      if(klass)img.className=klass;
      visible.set(key,img);
      return img;
    }
    function frame(img,table,n){
      check(active()&&img===visible.get(cfg.images[2])&&Array.isArray(table)&&table.length===4&&
        cfg.images.slice(2,6).every((k,i)=>k===table[i])&&Number.isInteger(n)&&n<=3&&
        (index<0?n===0:n>=index));
      if(index===n)return;
      source=img;
      index=n;
      if(img.getAttribute("src")!==table[n])img.src=table[n];
    }
    function flake(kind,x,y){
      if(batch)batch.pulses++;
      if(!active()||!Number.isFinite(x)||!Number.isFinite(y)||
          matchMedia("(prefers-reduced-motion: reduce)").matches||
          root.querySelectorAll("[data-flake]").length>=50)return;
      const rect=root.getBoundingClientRect(),el=document.createElement("i"),n=seed++;
      el.dataset.flake="";
      el.setAttribute("aria-hidden","true");
      el.style.left=(x-rect.left)+"px";
      el.style.top=(y-rect.top)+"px";
      el.style.width=(5+n%6)+"px";
      el.style.setProperty("--x",((n*47)%103-51)+"px");
      el.style.setProperty("--y",(14+n*11%51)+"px");
      el.style.setProperty("--tint",["#fce8a4","#d58950","#fff6d6","#adba64"][n%4]);
      el.addEventListener("animationend",()=>el.remove(),{once:true});
      root.appendChild(el);
    }
    function particles(stageRoot){
      check(stageRoot===root);
      return Object.fromEntries(cfg.fx.map(name=>[name,flake]));
    }
    const audio=Object.fromEntries(cfg.sound.map(name=>[name,()=>{if(batch)batch.sounds++}]));
    function phrase(book,page,key){
      check(book===alias&&page===3&&key===cfg.hint);
      return cfg.words[2];
    }
    function notice(el,text){
      check(active()&&el===root&&batch&&batch.second&&stage===0&&text===cfg.words[2]);
      batch.early=true;
      tell("earlyTip",text,"先把右边的瓶子拖到盘子上");
    }

    function receive(value){
      check(active()&&mounted&&value===ctx&&!confirmed&&done&&ticks===17&&index===3);
      confirmed=true;
      source.decode().then(()=>{
        if(!active())return;
        verify(source,cfg.images[5]);
        check(root.contains(source)&&dots.every(dot=>dot.hasAttribute("data-folio-lit")));
        hint.hidden=true;
        finished.hidden=false;
        instruction.textContent="本章已完成";
        hooks.done(lease);
      }).catch(()=>{if(active())fail()});
    }
    // The sixteen decorative callbacks can outlive the progress write. The
    // final callback alone may transfer the context, and only in this round.
    let delivering=false;
    function schedule(fn,ms){
      check(active()&&batch&&batch.second&&stage===1&&index===3&&ticks<17&&
        typeof fn==="function"&&ms===(ticks===16?320:ticks*90));
      const final=++ticks===17,deadline=performance.now()+ms;
      function run(){
        timers.delete(id);
        if(!active())return;
        const left=deadline-performance.now();
        if(left>0){
          id=setTimeout(run,Math.ceil(left));
          timers.add(id);
          return;
        }
        try{
          delivering=final;
          fn();
          if(final)check(confirmed);
        }finally{delivering=false}
      }
      let id=setTimeout(run,ms);
      timers.add(id);
      return id;
    }
    function refresh(){
      check(active()&&mounted);
      const lit=dots.map((dot,i)=>dot.className!==unlit[i]);
      const n=Number(lit[0])+Number(lit[1]);
      check((!lit[1]||lit[0])&&n>=stage&&n<=stage+1);
      if(n===stage)return;
      check(index===n+1);
      stage=n;
      dots.forEach((dot,i)=>dot.toggleAttribute("data-folio-lit",lit[i]));
      count.textContent=n+" / 2";
      if(n===1)tell("poured","浇好了","把左边的配料拖到盘子上两次");
    }
    function commit(second,submit,args){
      if(!active()||done)return;
      check(mounted&&!batch&&args.length===2);
      const before=stage;
      const event=batch={second,early:false,pulses:0,sounds:0};
      try{
        submit(...args);
        refresh();
        if(!second){
          check(stage<2&&ticks===0);
          return;
        }
        if(event.early){
          check(stage===0&&event.sounds===0&&event.pulses===0);
          return;
        }
        if(!event.sounds&&!event.pulses){
          check(stage===before&&!ticks);
          return;
        }
        // Observe the original accepted-drop effects. A DOM release by itself
        // never counts as a sprinkle. Only the original lights advance the step.
        check(before===1&&event.pulses===6&&event.sounds===1);
        if(stage===1){
          check(ticks===0&&!by("sprinkled"));
          tell("sprinkled","已经撒了一次","再拖一次左边的配料");
        }else{
          check(stage===2&&by("sprinkled")&&ticks===17);
          done=true;
          // Retire the last action prompt now. Only the original callback
          // and successful final image decode may reveal chapter completion.
          instruction.textContent="配料撒好了";
          hint.replaceChildren();
          hint.hidden=true;
        }
      }finally{batch=null}
    }
    function move(el,listener){
      check(!mounted&&!extra&&waiting.length===1&&waiting[0].el===el&&typeof listener==="function");
      extra=listener;
    }
    function queue(el,install,submit,capture){
      check(!mounted&&active()&&waiting.length<2&&capture===true&&
        typeof install==="function"&&typeof submit==="function");
      const second=waiting.length===1;
      let dispose;
      waiting.push({el,start(){
        const bind=(listen,transfer)=>install((name,cb)=>{
          if(name!=="pointermove"||second)return listen(name,cb);
          listen(name,function(e){
            cb.call(this,e);
            if(!active()||!mounted||done)return;
            extra.call(this,e);
            refresh();
          });
        },transfer);
        dispose=pointerSession(el,bind,(...args)=>commit(second,submit,args),capture);
      }});
      return ()=>dispose?.();
    }
    __maoeFinale(node,image,particles,audio,value=>{
      check(delivering);
      receive(value);
    },schedule,queue,lease.own,notice,phrase,frame,move)(ctx);
    check(waiting.length===2&&extra&&visible.size===4&&index===0);
    const locate=i=>visible.get(cfg.images[i]).parentElement;
    const dish=locate(2),layers=Array.from(root.children);
    check(locate(0).parentElement===root&&dish.parentElement.parentElement===root);
    locate(0).dataset.folioZone="back";
    dish.dataset.dish="";
    const glow=single(Array.from(dish.children).filter(el=>el.tagName==="DIV"));
    glow.dataset.dishLight="";
    const meter=single(layers.filter(el=>el.querySelectorAll("i").length===2));
    meter.dataset.folioZone="meter";
    dots=Array.from(meter.querySelectorAll("i"));
    unlit=dots.map(dot=>dot.className);
    const atmosphere=layers.filter(el=>el.tagName==="DIV"&&!el.children.length&&
        !el.style.background&&!el.style.width&&!el.style.zIndex).slice(-3);
    if(atmosphere.length===3){
      atmosphere.forEach((el,i)=>{el.dataset.folioZone=["light","grain","edge"][i]});
      atmosphere[1].style.backgroundImage='url("'+cfg.images[7]+'")';
    }
    for(const [i,slot] of waiting.entries()){
      const el=slot.el;
      check(el===locate(i?1:6)&&el.parentElement===dish.parentElement);
      el.dataset.folioPiece="";
      el.dataset.finaleTool=i?"sprinkle":"pour";
      el.style.setProperty("--folio-angle","var("+cfg.style[0]+",0deg)");
      el.style.setProperty("--folio-size","var("+cfg.style[1]+",1)");
      slot.start();
    }
    Promise.all(Array.from(visible.values(),img=>img.decode())).then(()=>{
      if(!active())return;
      for(const [key,img] of visible){
        verify(img,key);
        check(root.contains(img));
      }
      root.inert=false;
      for(const {el} of waiting){
        const r=el.getBoundingClientRect();
        check(r.width>0&&r.height>0&&el.contains(document.elementFromPoint(
          r.left+r.width/2,r.top+r.height/2)));
      }
      mounted=true;
      button.disabled=false;
      document.body.append(ready);
      hooks.ready(lease);
    }).catch(()=>{if(active())fail()});
  }
  function restart(){if(!closed)try{round()}catch{fail()}}
  button.addEventListener("click",e=>{
    if(e.isTrusted&&!button.disabled)restart();
  },{signal:life.signal});
  window.addEventListener("pagehide",end,{signal:life.signal});
  Promise.all(cfg.images.map(preload)).then(restart).catch(fail);
})();
"""
