"""Bind one original orbit registration to the lifetime of its own round."""

ORBIT_INPUT = r"""
const makeOrbitInput=(()=>{
  "use strict";
  const leases=new WeakSet(),stages=new WeakSet();
  const ends=["pointerup","pointercancel","pointerleave"];
  function check(ok){if(!ok)throw Error("ORBIT_INPUT")}
  function local(node){return node instanceof HTMLElement&&node.ownerDocument===document}
  return function makeOrbitInput(lease,stage,activity){
    check(arguments.length===3&&lease&&typeof lease.active==="function"&&
      lease.active()===true&&typeof lease.own==="function"&&!leases.has(lease)&&
      local(stage)&&typeof activity==="function");
    const handlers=new Map(),life=new AbortController();
    let target=null,mounted=false,pointer=null;
    const live=()=>!life.signal.aborted&&lease.active()===true;
    const attached=()=>stage.isConnected&&target.isConnected&&stage.contains(target);
    const ready=()=>attached()&&!document.hidden&&!stage.inert&&!target.inert;
    function listen(el,type,fn){
      check(arguments.length===3&&live()&&!mounted&&local(el)&&(!target||target===el)&&
        (el===stage||el instanceof HTMLDivElement)&&!handlers.has(type)&&typeof fn==="function");
      if(ends.includes(type)){
        check(fn.length===0&&fn!==handlers.get("pointerdown")&&
          ends.every(k=>!handlers.has(k)||fn===handlers.get(k)));
      }else if(type==="pointerdown"){
        check(fn.length===0&&ends.every(k=>fn!==handlers.get(k)));
      }else check(type==="pointermove"&&fn.length===1);
      target=el;
      handlers.set(type,fn);
    }
    function pause(event){
      if(pointer===null)return;
      pointer=null;
      // Up, leave and cancel all use the same verified original stop function.
      if(lease.active())handlers.get("pointercancel").call(target,event);
      if(live())activity("pause");
    }
    function stop(){
      if(life.signal.aborted)return;
      life.abort();
      try{pause()}finally{
        handlers.clear();
        if(mounted)stages.delete(stage);
      }
    }
    function mouse(e){
      return e.pointerType==="mouse"&&e.isPrimary===true&&
        Number.isInteger(e.pointerId)&&e.pointerId>=0;
    }
    function down(e){
      if(!ready()||pointer!==null||!mouse(e)||e.button!==0||e.buttons!==1)return;
      pointer=e.pointerId;
      handlers.get("pointerdown").call(target,e);
      if(live()&&pointer===e.pointerId)activity("start");
    }
    function move(e){
      if(!mouse(e)||pointer!==e.pointerId)return;
      if(!ready()||e.buttons!==1)return pause(e);
      handlers.get("pointermove").call(target,e);
      if(live()&&pointer===e.pointerId)activity("move");
    }
    function end(e){
      if(mouse(e)&&pointer===e.pointerId)pause(e);
    }
    function on(node,type,fn){
      node.addEventListener(type,e=>{
        if(!live()||e.isTrusted!==true)return;
        try{fn(e)}catch(error){stop();throw error}
      },{signal:life.signal});
    }
    function mount(){
      check(arguments.length===0&&live()&&!mounted&&handlers.size===5&&
        local(stage)&&local(target)&&attached()&&!stages.has(stage)&&
        !Object.hasOwn(stage,"addEventListener")&&!Object.hasOwn(target,"addEventListener"));
      mounted=true;
      stages.add(stage);
      try{
        on(target,"pointerdown",down);
        on(target,"pointermove",move);
        for(const name of [...ends,"lostpointercapture"])on(target,name,end);
        on(target,"blur",pause);
        on(window,"keydown",e=>{if(e.key==="Escape")pause(e)});
        on(window,"blur",pause);
        on(window,"pagehide",stop);
        on(document,"visibilitychange",e=>{if(document.hidden)pause(e)});
        return target;
      }catch(error){stop();throw error}
    }
    leases.add(lease);
    lease.own(stop);
    return Object.freeze({listen,mount,stop});
  };
})();
"""
