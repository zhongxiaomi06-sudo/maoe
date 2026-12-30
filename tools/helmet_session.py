"""Fixed browser-side lifetime helper for independently mounted rounds."""

# Keep this separate from the sealed observation scripts. Owners register
# synchronous disposers. An asynchronous continuation needs its own round gate.
ROUNDS = r"""function makeRounds(){
  "use strict";
  let current=null, cleaning=false, closed=false;
  function callback(fn){
    if(typeof fn!=="function")throw Error("ROUND_CALLBACK");
  }
  function clock(){
    const t=performance.now();
    if(!Number.isFinite(t)||t<0||t>Number.MAX_SAFE_INTEGER-2500)throw Error("ROUND_CLOCK");
    return t;
  }
  function end(){
    if(!current)return;
    const dispose=current;
    current=null;
    cleaning=true;
    try{dispose()}finally{cleaning=false}
  }
  function close(){
    closed=true;
    end();
  }
  function begin(){
    if(cleaning)throw Error("ROUND_CLEANING");
    end();
    // A disposer may have permanently closed the owner during end().
    if(closed)throw Error("ROUND_CLOSED");
    const owned=[];
    let cancelPending=null;
    const active=()=>current===dispose;
    const pending=()=>active()&&cancelPending!==null;
    function dispose(){
      const errors=[];
      function release(fn){
        try{fn()}catch(error){errors.push(error)}
      }
      if(cancelPending)release(cancelPending);
      while(owned.length)release(owned.pop());
      if(errors.length)throw new AggregateError(errors,"ROUND_CLEANUP");
    }
    function own(fn){
      callback(fn);
      // A resource acquired after its round ended cannot wait for another end.
      if(active())owned.push(fn);else fn();
    }
    function once(fn){
      callback(fn);
      return function(...args){
        if(!active()||!fn)return;
        const run=fn;
        fn=null;
        return Reflect.apply(run,this,args);
      };
    }
    function after(delay,fn){
      callback(fn);
      if(!active())throw Error("ROUND_INACTIVE");
      if(![2500,2000,1100,620].includes(delay))throw Error("ROUND_DELAY");
      if(cancelPending)throw Error("ROUND_PENDING");
      let last=clock(), handle, generation=0;
      const due=last+delay;
      function cancel(){
        if(cancelPending!==cancel)return;
        cancelPending=null;
        fn=null;
        clearTimeout(handle);
      }
      function arm(ms){
        const ticket=++generation;
        // Check the logical job and this wake-up, not a reusable timer ID.
        try{
          handle=setTimeout(()=>{
            if(!active()||cancelPending!==cancel||ticket!==generation)return;
            let now;
            try{
              now=clock();
              if(now<last)throw Error("ROUND_CLOCK");
            }catch(error){
              cancelPending=null;
              fn=null;
              throw error;
            }
            // Timers may fire early. Background throttling may also make them
            // late. Only monotonic elapsed time admits the original effect.
            if(now<due){
              last=now;
              arm(Math.ceil(due-now));
              return;
            }
            const run=fn;
            fn=null;
            cancelPending=null;
            run();
          },ms);
        }catch(error){
          cancelPending=null;
          fn=null;
          throw error;
        }
      }
      cancelPending=cancel;
      arm(delay);
      return cancel;
    }
    current=dispose;
    return Object.freeze({active,own,once,after,pending});
  }
  return Object.freeze({begin,end,close});
}
"""
