"""Fixed four-frame image handoff for a single press-and-hold round."""

# The trusted loader validates the local files and supplies independent, ordered
# names. Bind the helper's original image before mounting if needed. Only a
# connected scene can advance. Reading back src does not prove decode or paint.
HOLD_IMAGES = r"""
const makeHoldImages=(()=>{
  "use strict";
  const leases=new WeakSet(),used=new WeakSet();
  function check(ok){if(!ok)throw Error("HOLD_IMAGE")}
  function keys(values){
    check(Array.isArray(values)&&Object.getPrototypeOf(values)===Array.prototype&&
      values.length===4&&Reflect.ownKeys(values).length===5);
    const result=[];
    for(let i=0;i<4;i++){
      const slot=Object.getOwnPropertyDescriptor(values,i);
      check(slot&&slot.enumerable&&Object.hasOwn(slot,"value")&&typeof slot.value==="string"&&
        /^[A-Za-z0-9_-]{1,64}\.(?:png|webp)$/.test(slot.value));
      result.push(slot.value);
    }
    check(new Set(result.map(name=>name.toLowerCase())).size===4);
    return result;
  }
  return function makeHoldImages(lease,root,list,names){
    check(arguments.length===4&&lease&&typeof lease.active==="function"&&
      typeof lease.own==="function"&&lease.active()===true&&!leases.has(lease)&&
      root instanceof HTMLElement&&root.ownerDocument===document&&list!==names);
    const pinned=keys(names);
    check(keys(list).every((value,i)=>value===pinned[i]));
    Object.freeze(list);
    let image=null,next=0,busy=false;
    function verify(img,expected,mounted){
      check(lease.active()===true&&img instanceof HTMLImageElement&&
        root.ownerDocument===document&&img.ownerDocument===document&&
        document.baseURI===document.URL&&!img.hasAttribute("srcset")&&!img.closest("picture")&&
        img.getAttribute("src")===expected);
      if(mounted||img.isConnected)check(root.isConnected&&img.isConnected&&root.contains(img));
    }
    function bind(img){
      check(arguments.length===1&&!image&&!used.has(img));
      verify(img,pinned[0],false);
      used.add(img);
      image=img;
    }
    function frame(img,values,index){
      check(arguments.length===3&&!busy&&image&&image===img&&values===list&&
        Object.is(index,next)&&next<4);
      busy=true;
      try{
        verify(img,pinned[Math.max(0,next-1)],true);
        // Frame zero already belongs to the helper. Do not reload it.
        if(next!==0){
          img.setAttribute("src",pinned[next]);
          verify(img,pinned[next],true);
        }
        next++;
      }finally{busy=false}
    }
    leases.add(lease);
    lease.own(()=>{image=null});
    return Object.freeze({bind,frame});
  };
})();
"""
