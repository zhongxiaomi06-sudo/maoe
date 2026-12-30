"""Local scene ownership. Only the selected original callback commits a chapter."""

STYLE = """
body[data-chapter="3"] #copy{text-align:center;text-indent:0;text-wrap:balance}
body[data-chapter="3"] #stage [data-orbit-center]{
  position:absolute;transform:translate(-50%,-50%);line-height:0;
}
body[data-chapter="3"] #stage[data-orbit-control]{
  touch-action:none;cursor:grab;pointer-events:auto;outline-offset:6px;
  -webkit-tap-highlight-color:transparent;
}
body[data-chapter="3"] #stage[data-orbit-control]:active{cursor:grabbing}
body[data-chapter="3"] #stage[data-orbit-control]:focus-visible{
  outline:2px solid #ffe2a1;box-shadow:0 0 0 7px #1c322775;border-radius:50%;
}
body[data-chapter="3"] #stage [aria-disabled="true"]{cursor:default}
body[data-chapter="3"] main>aside::after,
body[data-chapter="3"] #keyboardHint,body[data-chapter="3"] #finished{
  grid-area:5/1;align-self:center;margin:clamp(18px,3vh,32px) 0 0;
}
body[data-chapter="3"] main>aside::after,body[data-chapter="3"] #keyboardHint{
  font-size:clamp(15px,1.8vh,18px);line-height:1.85;
}
body[data-chapter="3"] main>aside::after{content:"";block-size:2lh;pointer-events:none}
body[data-chapter="3"] #keyboardHint{color:#e2ce9e;letter-spacing:.045em;white-space:pre-line}
body[data-chapter="3"] #keyboardHint::first-line{color:#fff0c1;font-weight:600}
body[data-chapter="3"] #finished{position:static;max-width:17em;text-wrap:balance}

body[data-chapter="3"] #stage{touch-action:none;user-select:none}
body[data-chapter="3"] #stage [data-orbit-hand]{
  position:absolute;pointer-events:none;bottom:auto;right:auto;transform:translate(-50%,-50%)
}
body[data-chapter="3"] #stage [data-orbit-utensil]{
  left:81%!important;top:54%!important;width:84%!important;line-height:0;
  transform-origin:13% 50%;filter:drop-shadow(0 3px 2px #41220b55)
}
body[data-chapter="3"] #stage [data-orbit-utensil]>img{
  clip-path:inset(0 76% 0 0)
}
body[data-chapter="3"] #stage [data-orbit-finish]{
  position:absolute;inset:0;width:100%;height:100%;object-fit:contain;
}
body[data-chapter="3"] #stage [data-orbit-bowl]{position:absolute;line-height:0}
body[data-chapter="3"] #stage>i[data-orbit-leaf]{
  position:absolute;z-index:11;pointer-events:none;border-radius:95% 10% 95% 12%;
  background:linear-gradient(45deg,var(--deep) 44%,#ffe4a7 49%,var(--pale) 58%);
  box-shadow:0 2px 3px #51240e43;aspect-ratio:1.52;
  animation:orbit-fall .96s cubic-bezier(.2,.62,.55,1) both;
}
@keyframes orbit-fall{
  0%{opacity:0;transform:translate(-50%,-50%) rotate(-23deg) scale(.45)}
  24%{opacity:.92;transform:translate(calc(var(--dx)*.45),-28px) rotate(64deg)}
  100%{opacity:0;transform:translate(var(--dx),var(--dy)) rotate(var(--rotate))}
}
@media(prefers-reduced-motion:reduce){#stage>i[data-orbit-leaf]{display:none}}
"""

SCRIPT = r"""
;(function(){
  const by=id=>document.getElementById(id),root=by("stage"),button=by("restart");
  const count=by("count"),instruction=by("instruction"),finished=by("finished");
  const owner=makeRounds(),life=new AbortController(),pool=new Map(),hooks=__folioOwner92;
  const check=value=>{if(!value)throw Error("ORBIT_STATE")};
  const single=nodes=>{check(nodes.length===1);return nodes[0]};
  const hint=document.createElement("p");
  hint.id="keyboardHint";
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
    instruction.textContent="画面载入失败";
  }
  function verify(img,key){
    const i=cfg.images.indexOf(key);
    check(i>=0&&img.getAttribute("src")===key&&img.complete&&
      img.currentSrc===new URL(key,document.baseURI).href&&
      img.naturalWidth===cfg.size[i][0]&&img.naturalHeight===cfg.size[i][1]);
  }
  async function preload(key){
    const img=new Image();
    img.alt="";
    img.draggable=false;
    img.src=key;
    await img.decode();
    if(closed)return;
    verify(img,key);
    pool.set(key,img);
  }
  function round(){
    const lease=owner.begin(), ready=document.createElement("i");
    hooks.begin(lease);
    lease.own(()=>{ready.remove();root.replaceChildren()});
    root.replaceChildren();
    root.inert=true;
    hint.hidden=false;
    button.disabled=true;
    instruction.textContent=cfg.words[2];
    finished.hidden=true;
    ready.id="ready";
    ready.setAttribute("aria-hidden","true");
    const quiet=()=>lease.active()&&!closed;
    const ctx=Object.freeze({[cfg.ctx[0]]:cfg.chapter,[cfg.ctx[1]]:root});
    const nodes=[],visible=[];
    let mounted=false,submitted=false;
    function node(tag,klass){
      check(quiet()&&["div","i"].includes(tag)&&arguments.length<=2);
      const el=document.createElement(tag);
      if(klass)el.className=klass;
      nodes.push(el);
      return el;
    }
    function image(key,klass,alt){
      check(quiet()&&pool.has(key));
      const img=pool.get(key).cloneNode(false);
      img.alt=typeof alt==="string"?alt:"";
      if(klass)img.className=klass;
      visible.push(img);
      return img;
    }

    const input=makeOrbitInput(lease,root,activity);
    const audio=Object.fromEntries(cfg.sound.map(key=>[key,()=>{}]));
    const help="按住鼠标，沿着碗边绕圈\n松开可暂停，再按住继续";
    hint.textContent=help;
    let target,bowl,overlay,dots,hand,unlit;
    count.textContent="0%";
    hint.setAttribute("role","status");
    hint.setAttribute("aria-atomic","true");
    const region=root.getAttribute("role"),label=root.getAttribute("aria-label");
    const describe=root.getAttribute("aria-describedby"),live=count.getAttribute("aria-live");
    root.setAttribute("role","group");
    root.setAttribute("aria-label",cfg.words[0]);
    root.setAttribute("aria-describedby","instruction keyboardHint");
    count.setAttribute("aria-live","off");
    lease.own(()=>{
      for(const [el,name,value] of [[root,"role",region],[root,"aria-label",label],
          [root,"aria-describedby",describe],[count,"aria-live",live]]){
        if(value===null)el.removeAttribute(name);else el.setAttribute(name,value);
      }
    });
    let state="idle",last=0,note=null;
    lease.own(()=>clearTimeout(note));
    function register(el){
      check(!Object.hasOwn(el,"addEventListener"));
      Object.defineProperty(el,"addEventListener",{
        configurable:true,value:(...args)=>input.listen(el,...args)
      });
    }
    function registerNode(...args){
      const el=node(...args);
      register(el);
      return el;
    }
    // All particles are drawn locally. No particle key becomes a resource URL.
    let seed=0;
    function leaf(...args){
      if(!quiet()||!mounted||root.querySelectorAll("[data-orbit-leaf]").length>=18||
          matchMedia("(prefers-reduced-motion: reduce)").matches)return;
      const rect=root.getBoundingClientRect();
      const xy=args.length===4?args.slice(1,3):args.slice(0,2);
      if(!xy.every(Number.isFinite))return;
      const i=document.createElement("i"),n=seed++;
      const [deep,pale]=[["#b86e20","#ffd576"],["#9d4d27","#f3a657"],
        ["#647e38","#d5dd72"],["#ad4b37","#f19047"]][n%4];
      i.dataset.orbitLeaf="";
      i.setAttribute("aria-hidden","true");
      i.style.left=(xy[0]-rect.left)+"px";
      i.style.top=(xy[1]-rect.top)+"px";
      i.style.width=(10+(n*3)%9)+"px";
      i.style.setProperty("--deep",deep);
      i.style.setProperty("--pale",pale);
      i.style.setProperty("--dx",((n*37)%111-54)+"px");
      i.style.setProperty("--dy",(32+n*17%42)+"px");
      i.style.setProperty("--rotate",((n%2?-1:1)*(154+n%78))+"deg");
      i.addEventListener("animationend",()=>i.remove(),{once:true});
      root.appendChild(i);
    }
    const particles=el=>{
      check(el===root);
      return Object.fromEntries(cfg.fx.map(k=>[k,leaf]));
    };
    function receive(value){
      check(quiet()&&mounted&&!submitted&&value===ctx&&state==="held");
      // Let the rest of this exact original move finish before changing the DOM.
      submitted=true;
    }
    function activity(kind){
      check(quiet()&&mounted);
      clearTimeout(note);
      if(kind==="start"){
        check(state!=="held");
        state="held";
        hint.textContent=help;
        return;
      }
      if(kind==="pause"){
        state="paused";
        if(!submitted&&last>0){
          const tip=document.createElement("span");
          tip.id="orbitPaused";
          tip.textContent="已暂停 · 按住继续";
          const shown=count.textContent,reading=overlay.style.opacity;
          const lights=dots.map(dot=>dot.className);
          note=setTimeout(()=>{
            if(!quiet()||submitted||state!=="paused")return;
            if(shown!==count.textContent||reading!==overlay.style.opacity||
               dots.some((dot,i)=>dot.className!==lights[i]))return fail();
            hint.replaceChildren(tip,"\n顺时针和逆时针都可以");
          },240);
        }
        return;
      }
      check(state==="held"&&kind==="move");
      const text=overlay.style.opacity,fraction=Number(text);
      check(text!==""&&Number.isFinite(fraction)&&fraction>=last&&fraction<=1);
      last=fraction;
      const lit=dots.map((dot,i)=>dot.className!==unlit[i]);
      check(lit.every((v,i)=>!v||i===0||lit[i-1]));
      if(submitted)check(fraction===1&&lit.every(Boolean));
      dots.forEach((dot,i)=>dot.toggleAttribute("data-folio-lit",lit[i]));
      count.textContent=(submitted?100:Math.min(99,Math.floor(fraction*100)))+"%";
      if(!submitted)return;
      input.stop();
      state="done";
      hand.hidden=true;
      target.removeAttribute("data-orbit-control");
      root.setAttribute("aria-describedby","finished");
      finished.hidden=false;
      hint.hidden=true;
      instruction.textContent="本章已完成";
      hooks.done(lease);
    }
    register(root);
    try{
      __maoeOrbit(registerNode,image,particles,audio,receive)(ctx);
    }finally{
      for(const el of [root,...nodes])delete el.addEventListener;
    }
    target=input.mount();
    target.dataset.orbitControl="";
    lease.own(()=>target.removeAttribute("data-orbit-control"));
    const layers=Array.from(root.children);
    const meter=single(layers.filter(el=>el.querySelectorAll("i").length===3));
    meter.dataset.folioZone="meter";
    dots=Array.from(meter.querySelectorAll("i"));
    unlit=dots.map(dot=>dot.className);
    const locate=n=>single(visible.filter(el=>el.getAttribute("src")===cfg.images[n]));
    const back=locate(0).parentElement;
    back.dataset.folioZone="back";
    overlay=locate(1);
    bowl=locate(2).parentElement;
    check(target===root&&overlay.parentElement===bowl&&back!==bowl&&back.parentElement===root);
    bowl.dataset.orbitBowl="";
    if(!bowl.style.transform.includes("translate")&&!bowl.style.translate)
      bowl.dataset.orbitCenter="";
    overlay.dataset.orbitFinish="";
    hand=locate(7).parentElement;
    hand.dataset.orbitHand="";
    if(cfg.size[7][0]===1469&&cfg.size[7][1]===447)hand.dataset.orbitUtensil="";
    for(const i of [3,4,5,6,8,9]){
      const el=locate(i).parentElement;
      el.dataset.folioPiece="";
      el.style.setProperty("--folio-angle","var("+cfg.style[0]+",0deg)");
      el.style.setProperty("--folio-size","var("+cfg.style[1]+",1)");
      el.setAttribute("aria-hidden","true");
    }
    const atmosphere=layers.filter(el=>el.tagName==="DIV"&&!el.children.length&&
        !el.style.background&&!el.style.width&&!el.style.zIndex).slice(-3);
    if(atmosphere.length===3){
      atmosphere.forEach((el,i)=>{el.dataset.folioZone=["light","grain","edge"][i]});
      atmosphere[1].style.backgroundImage='url("'+cfg.images[10]+'")';
    }
    check(visible.length===10);
    Promise.all(visible.map(el=>el.decode())).then(()=>{
      if(!quiet())return;
      for(const img of visible){
        verify(img,img.getAttribute("src"));
        check(img.isConnected&&root.contains(img));
      }
      const r=bowl.getBoundingClientRect();
      check(r.width>0&&r.height>0);
      root.inert=false;
      check(target.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)));
      count.textContent="0%";
      mounted=true;
      button.disabled=false;
      document.body.append(ready);
      hooks.ready(lease);
    }).catch(fail);
  }
  function restart(){if(!closed)try{round()}catch{fail()}}
  button.addEventListener("click",e=>{
    if(e.isTrusted&&!button.disabled)restart();
  },{signal:life.signal});
  window.addEventListener("pagehide",end,{signal:life.signal});
  Promise.all(cfg.images.map(preload)).then(restart).catch(fail);
})();
"""
