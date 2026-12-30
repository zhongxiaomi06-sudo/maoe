"""Fixed clock for the isolated press-and-hold registration only."""

# Supply the three methods as lexical timer bindings. The host also calls pause()
# on release, pointer cancellation, exit and blur. Only the original callbacks
# own the stage and partial beat count. An armed final delay survives a release,
# but the lease disposes both types of task before the next round can start.
HOLD_CLOCK = r"""
const makeHoldClock=(()=>{
  "use strict";
  const bindings=new WeakMap();
  return function makeHoldClock(lease){
    if(!lease||typeof lease.active!=="function"||typeof lease.own!=="function")
      throw Error("HOLD_LEASE");
    function live(){
      if(!lease.active())throw Error("HOLD_INACTIVE");
    }
    live();
    if(bindings.has(lease))return bindings.get(lease);

    let current=null,finished=false,serial=0,last=0;
    function now(){
      const value=performance.now();
      if(!Number.isFinite(value)||value<last||value>Number.MAX_SAFE_INTEGER-700)
        throw Error("HOLD_CLOCK");
      last=value;
      return value;
    }
    function cancel(){
      const task=current;
      current=null;
      if(task)clearTimeout(task.handle);
    }
    function pause(){
      if(!finished)cancel();
    }
    function clear(token){
      if(current&&current.token===token)pause();
    }
    function arm(task,ms){
      // Native timer IDs can be reused. Check both this press and this wake-up.
      const ticket=++task.ticket;
      try{
        task.handle=setTimeout(()=>{
          if(current!==task||task.ticket!==ticket||!lease.active())return;
          task.ticket++;
          try{
            const time=now();
            if(time<task.due){
              arm(task,Math.ceil(task.due-time));
              return;
            }
            const callback=task.callback;
            if(finished)current=null;
            callback();
            // The callback may have released, completed or restarted. A late
            // wake advances only one beat, never a batch of unobserved beats.
            if(current===task&&lease.active()){
              task.due=time+260;
              arm(task,Math.max(0,Math.ceil(task.due-now())));
            }
          }catch(error){
            // A failing beat might already have scheduled the final callback.
            if(current===task)current=null;
            else cancel();
            throw error;
          }
        },ms);
      }catch(error){
        if(current===task)current=null;
        throw error;
      }
    }
    function register(final,callback,delay){
      live();
      if(typeof callback!=="function")throw Error("HOLD_CALLBACK");
      if(delay!==(final?700:260))throw Error("HOLD_DELAY");
      if(finished)throw Error("HOLD_FINISHED");
      if(current&&!final)return current.token;
      if(final){
        finished=true;
        cancel();
      }
      const task={callback,token:++serial,due:now()+delay,ticket:0,handle:null};
      current=task;
      arm(task,delay);
      return task.token;
    }
    const api=Object.freeze({
      setInterval(callback,delay){
        if(arguments.length!==2)throw Error("HOLD_ARGUMENTS");
        return register(false,callback,delay);
      },
      clearInterval:clear,
      setTimeout(callback,delay){
        if(arguments.length!==2)throw Error("HOLD_ARGUMENTS");
        return register(true,callback,delay);
      },
      pause
    });
    lease.own(cancel);
    bindings.set(lease,api);
    return api;
  };
})();
"""
