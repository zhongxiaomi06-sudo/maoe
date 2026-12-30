"""A chapter surround. The original registration alone advances the four images."""

STYLE = """
#press{
  pointer-events:auto;touch-action:none;cursor:pointer;outline-offset:6px;
  border-radius:44%;-webkit-tap-highlight-color:transparent;
}
#press:focus-visible{outline:none}
#press:focus-visible::after{
  content:"";position:absolute;inset:-7px;pointer-events:none;border-radius:14px;
  outline:2px solid #fff5bf;box-shadow:0 0 0 4px #183028b3;
}
#press:active img{filter:drop-shadow(0 0 13px #ffd978a6)}
#stage [data-center]{position:absolute;transform:translate(-50%,-50%)}
#stage>[data-folio-zone=meter]{z-index:14}
#stage>[data-folio-zone=meter] i{transition:background-color 180ms,box-shadow 180ms}
#stage>[data-folio-zone=meter] i:last-child{border-radius:2px;transform:rotate(45deg)}
#stage>[data-folio-zone=meter] i[data-folio-lit]{background:#ffdf89}
#stage>[data-folio-zone=front]{pointer-events:none}
#stage [data-hand]{pointer-events:none}
#copy{text-align:center;text-indent:0;text-wrap:balance;letter-spacing:.055em}
main>aside::after,#keyboardHint,#finished{
  grid-area:5/1;align-self:center;margin:clamp(18px,3vh,32px) 0 0;
}
main>aside::after,#keyboardHint{font-size:clamp(15px,1.8vh,18px);line-height:1.85}
main>aside::after{content:"";block-size:2lh;pointer-events:none}
#keyboardHint{color:#e2ce9e;letter-spacing:.045em;white-space:pre-line;text-wrap:balance}
#keyboardHint::first-line{color:#fff0c1;font-weight:600}
#finished{position:static;max-width:17em;text-wrap:balance}
#instruction:empty{margin:0}
#stage>i[data-vapour]{
  pointer-events:none;position:absolute;z-index:9;width:7%;aspect-ratio:1;
  background:radial-gradient(circle,#fff5d9ad,transparent 68%);border-radius:50%;
  animation:lift 900ms ease-out both;
}
@keyframes lift{
  from{opacity:0}30%{opacity:.85}to{opacity:0;transform:translate(10px,-44px) scale(2)}
}
@media(prefers-reduced-motion:reduce){#stage>i[data-vapour]{display:none}}
"""

SCRIPT = r"""
;(function(){
  const by=id=>document.getElementById(id),root=by("stage"),button=by("restart");
  const count=by("count"),instruction=by("instruction"),finished=by("finished");
  const owner=makeRounds(),life=new AbortController(),pool=new Map();
  [by("title"),by("copy"),instruction,finished].forEach((el,i)=>el.textContent=cfg.words[i]);
  const hint=document.createElement("p");
  hint.id="keyboardHint";
  const help="按住锅身加热，松开暂停\n键盘可按 Tab 选中锅身，再按空格或回车";
  hint.textContent=help;
  button.after(hint);
  const check=value=>{if(!value)throw Error("PRESS_STATE")};
  const single=nodes=>{check(nodes.length===1);return nodes[0]};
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
    root.replaceChildren();
  }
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
    verify(img,key);
    pool.set(key,img);
  }
  function round(){
    const lease=owner.begin(),clock=makeHoldClock(lease);
    const input=makeHoldInput(lease,clock,activity);
    const list=cfg.chapter[cfg.frameKey];
    const frames=makeHoldImages(lease,root,list,cfg.images.slice(2,6));
    const ctx=Object.freeze({[cfg.ctx[0]]:cfg.chapter,[cfg.ctx[1]]:root});
    const nodes=[],visible=[],ready=document.createElement("i");
    let target,main,dots,mounted=false,submitted=false,painted=0,issued=0,complete=false;
    let finalTime=null;
    const quiet=()=>lease.active()&&!closed;
    function invalid(){if(quiet())fail()}
    lease.own(()=>{ready.remove();root.replaceChildren()});
    root.replaceChildren();
    root.inert=true;
    hint.hidden=false;
    hint.textContent=help;
    button.disabled=true;
    count.textContent="";
    instruction.textContent=cfg.words[2];
    finished.hidden=true;
    ready.id="ready";
    ready.setAttribute("aria-hidden","true");
    function node(tag,klass){
      check(quiet()&&["div","i"].includes(tag)&&arguments.length<=2);
      const el=document.createElement(tag);
      if(klass)el.className=klass;
      Object.defineProperty(el,"addEventListener",{configurable:true,
        value:(...args)=>input.listen(el,...args)});
      nodes.push(el);
      return el;
    }
    function image(key,klass,alt){
      check(quiet()&&pool.has(key)&&[0,2,6,7].includes(cfg.images.indexOf(key)));
      const img=pool.get(key).cloneNode(false);
      img.alt=typeof alt==="string"?alt:"";
      if(klass)img.className=klass;
      visible.push(img);
      if(key===list[0]){
        check(!main);
        main=img;
        frames.bind(img);
      }
      return img;
    }
    const audio=Object.create(null);
    for(const k of cfg.sound)audio[k]=()=>{};
    const particles=stage=>{
      check(stage===root);
      const emit=()=>{
        if(!quiet()||!mounted||!target||submitted||root.querySelectorAll("[data-vapour]").length>=8||
            matchMedia("(prefers-reduced-motion: reduce)").matches)return;
        const puff=document.createElement("i"),box=target.getBoundingClientRect();
        const page=root.getBoundingClientRect();
        puff.setAttribute("data-vapour","");
        puff.style.left=(box.left+box.width*(.30+Math.random()*.34)-page.left)+"px";
        puff.style.top=(box.top+.22*box.height-page.top)+"px";
        puff.addEventListener("animationend",()=>puff.remove(),{once:true});
        root.appendChild(puff);
      };
      return Object.fromEntries(cfg.fx.map(name=>[name,emit]));
    };
    function reveal(){
      if(!submitted||painted!==4||complete)return;
      complete=true;
      finished.hidden=false;
      instruction.textContent="本章已完成";
      hint.hidden=true;
      target.setAttribute("aria-disabled","true");
      target.tabIndex=-1;
      input.stop();
    }
    function receive(value){
      check(quiet()&&mounted&&!submitted&&value===ctx&&issued===4&&finalTime!==null&&
        performance.now()-finalTime>=700);
      submitted=true;
      reveal();
    }
    function show(img,order,index){
      check(quiet()&&img===main&&issued===index&&order===list);
      frames.frame(img,order,index);
      issued++;
      if(index===3)finalTime=performance.now();
      if(!index)return;
      target.setAttribute("aria-busy","true");
      img.decode().then(()=>{
        if(!quiet())return;
        check(target.contains(img)&&img.isConnected&&painted===index);
        verify(img,list[index]);
        painted++;
        count.textContent=painted+" / 4";
        dots[index].setAttribute("data-folio-lit","");
        dots[index].id="frame"+painted;
        target.removeAttribute("aria-busy");
        reveal();
      }).catch(invalid);
    }
    __maoePress(node,image,particles,audio,receive,clock.setInterval,clock.clearInterval,
      clock.setTimeout,show)(ctx);
    check(issued===1&&visible.length===4&&new Set(visible.map(el=>el.src)).size===4);
    for(const el of nodes)delete el.addEventListener;
    target=input.mount(root);
    check(target.contains(main));
    // Accept a pause only after a full stage interval with no new frame.
    // This timer is for the hint. It cannot advance the game or its clock.
    let note=null;
    lease.own(()=>clearTimeout(note));
    function activity(state){
      clearTimeout(note);
      hint.textContent=help;
      if(state!=="pause"||issued>=4||issued<2)return;
      const expected=issued;
      const since=performance.now();
      note=setTimeout(()=>{
        if(!quiet()||issued!==expected||painted!==expected||submitted||
            performance.now()-since<780)return;
        const tip=document.createElement("span");
        tip.id="paused";
        tip.textContent="已暂停 · 按住继续";
        hint.replaceChildren(tip);
      },1000);
    }
    target.setAttribute("aria-label","按住锅身加热，松开暂停。"+cfg.words[2]);
    target.setAttribute("aria-describedby","keyboardHint");
    const layers=Array.from(root.children);
    const meter=single(layers.filter(el=>el.querySelectorAll("i").length===4));
    meter.dataset.folioZone="meter";
    dots=Array.from(meter.querySelectorAll("i"));
    const locate=n=>single(visible.filter(el=>el.getAttribute("src")===cfg.images[n]));
    const back=locate(0).parentElement,hand=locate(6).parentElement,front=locate(7).parentElement;
    check(back.parentElement===root&&root.contains(hand)&&root.contains(front)&&
      front!==target&&hand!==target&&back!==target);
    back.dataset.folioZone="back";
    front.dataset.folioPiece="";
    front.style.setProperty("--folio-angle","var("+cfg.style[0]+",0deg)");
    front.style.setProperty("--folio-size","var("+cfg.style[1]+",1)");
    front.setAttribute("aria-hidden","true");
    hand.dataset.hand="";
    for(const el of [target,hand]){
      el.style.position="absolute";
      if(!el.style.transform.includes("translate")&&!el.style.translate)el.dataset.center="";
    }
    const atmosphere=layers.filter(el=>el.tagName==="DIV"&&!el.children.length&&
        !el.style.background&&!el.style.width&&!el.style.zIndex).slice(-3);
    if(atmosphere.length===3){
      atmosphere.forEach((el,i)=>{el.dataset.folioZone=["light","grain","edge"][i]});
      atmosphere[1].style.backgroundImage='url("'+cfg.images[8]+'")';
    }
    Promise.all(visible.map(el=>el.decode())).then(()=>{
      if(!quiet())return;
      for(const img of visible){
        verify(img,img.getAttribute("src"));
        check(img.isConnected&&root.contains(img)&&img.offsetWidth>0&&img.offsetHeight>0);
      }
      check(issued===1&&painted===0&&dots.length===4);
      root.inert=false;
      const r=target.getBoundingClientRect(),b=root.getBoundingClientRect();
      // The original arm enters from the right. Keep that crop, but lift
      // its fingers clear of the lower frame without touching the hit area.
      const decoration=hand.getBoundingClientRect();
      const overflow=decoration.bottom-b.bottom;
      if(overflow>0&&overflow<b.height*.16&&decoration.top-overflow-4>r.bottom){
        hand.style.translate="0 "+(-Math.ceil(overflow+4))+"px";
        check(hand.getBoundingClientRect().bottom<=b.bottom);
      }
      check(r.width>0&&r.height>0&&target.contains(document.elementFromPoint(
        b.left+b.width/2,b.top+b.height*.55)));
      painted=1;
      count.textContent="1 / 4";
      dots[0].setAttribute("data-folio-lit","");
      mounted=true;
      button.disabled=false;
      document.body.append(ready);
    }).catch(invalid);
  }
  function restart(){if(!closed)try{round()}catch{fail()}}
  button.addEventListener("click",e=>{
    if(e.isTrusted&&!button.disabled)restart();
  },{signal:life.signal});
  window.addEventListener("pagehide",end,{signal:life.signal});
  Promise.all(cfg.images.map(preload)).then(restart).catch(fail);
})();
"""
