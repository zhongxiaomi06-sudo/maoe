"""Native input for the isolated press-and-hold registration."""

# The adapter collects just the original five listeners on one node. It removes
# its per-node addEventListener override before handing the connected root back.
HOLD_INPUT = r"""
const makeHoldInput=(()=>{
  "use strict";
  const leases=new WeakSet(),controls=new WeakSet();
  const ends=["pointerup","pointerleave","pointercancel"];
  function check(ok){if(!ok)throw Error("HOLD_INPUT")}
  function local(node){return node instanceof HTMLElement&&node.ownerDocument===document}
  return function makeHoldInput(lease,clock,activity=()=>{}){
    check([2,3].includes(arguments.length)&&typeof activity==="function"&&
      lease&&typeof lease.active==="function"&&lease.active()===true&&
      typeof lease.own==="function"&&!leases.has(lease)&&clock&&typeof clock.pause==="function");
    const handlers=new Map(),life=new AbortController();
    let target=null,root=null,pointer=null,key=null;
    const live=()=>!life.signal.aborted&&lease.active()===true;
    function listen(node,type,handler){
      check(arguments.length===3&&live()&&!root&&local(node)&&(!target||target===node)&&
        !handlers.has(type)&&typeof handler==="function");
      if(ends.includes(type)){
        check(handler.length===0&&ends.every(name=>!handlers.has(name)||handlers.get(name)===handler));
      }else{
        check((type==="pointerdown"||type==="keydown")&&handler.length===1&&
          handler!==handlers.get(type==="keydown"?"pointerdown":"keydown"));
      }
      target=node;
      handlers.set(type,handler);
    }
    function release(){
      const held=pointer!==null;
      pointer=null;
      try{
        if(held&&lease.active())handlers.get("pointerup").call(target);
      }finally{clock.pause()}
    }
    function pause(){
      key=null;
      release();
    }
    function stop(){
      if(life.signal.aborted)return;
      life.abort();
      try{pause()}finally{handlers.clear()}
    }
    function ready(){
      return live()&&!document.hidden&&root.isConnected&&target.isConnected&&root.contains(target)&&
        target.getAttribute("aria-busy")!=="true";
    }
    function down(e){
      if(!ready()||pointer!==null||key!==null||e.pointerType!=="mouse"||!e.isPrimary||
         !Number.isInteger(e.pointerId)||e.button!==0||e.buttons!==1)return;
      pointer=e.pointerId;
      try{
        // Preserve keyboard access even if the original handler prevents default focus.
        target.focus({preventScroll:true});
        if(ready()&&pointer===e.pointerId){
          activity("resume");
          handlers.get("pointerdown").call(target,e);
        }
      }catch(error){
        stop();
        throw error;
      }
    }
    function end(e){
      if(pointer!==null&&e.pointerId===pointer){
        release();
        if(live()&&e.type==="pointerup"&&e.button===0)activity("pause");
      }
    }
    function activate(e){
      if(e.target!==target||(e.key!==" "&&e.key!=="Enter"))return;
      e.preventDefault();
      if(!ready()||document.activeElement!==target||pointer!==null||key!==null||
         e.repeat||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.isComposing)return;
      key=e.key;
      try{
        activity("resume");
        handlers.get("keydown").call(target,e);
      }
      catch(error){stop();throw error}
    }
    function on(node,type,fn){
      node.addEventListener(type,e=>{
        if(live()&&e.isTrusted===true)fn(e);
      },{signal:life.signal});
    }
    function mount(stage){
      check(arguments.length===1&&live()&&!root&&handlers.size===5&&
        local(stage)&&stage.isConnected&&local(target)&&target!==stage&&target.isConnected&&
        stage.contains(target)&&target.getAttribute("role")==="button"&&target.tabIndex===0&&
        !Object.hasOwn(target,"addEventListener")&&!controls.has(target)&&
        !document.getElementById("press"));
      root=stage;
      controls.add(target);
      target.id="press";
      try{
        on(target,"pointerdown",down);
        for(const name of [...ends,"lostpointercapture"])on(target,name,end);
        // Mouse chording can change buttons without a pointerup.
        on(target,"pointermove",e=>{if(e.buttons!==1)end(e)});
        on(target,"keydown",activate);
        on(target,"keyup",e=>{if(key===e.key)key=null});
        on(target,"blur",pause);
        on(window,"keydown",e=>{if(e.key==="Escape")pause()});
        on(window,"blur",pause);
        on(window,"pagehide",stop);
        on(document,"visibilitychange",()=>{if(document.hidden)pause()});
        return target;
      }catch(error){stop();throw error}
    }
    leases.add(lease);
    lease.own(stop);
    return Object.freeze({listen,mount,stop});
  };
})();
"""
