// Bound before the host loads. The only call is a synchronous read on the
// density instance attached to the already inspected world.
(()=>{
  'use strict'
  const own=Object.getOwnPropertyDescriptor,proto=Object.getPrototypeOf
  const finite=Number.isFinite,same=Object.is,apply=Reflect.apply
  const ordinary=Function.prototype
  return (world,Class,arg,point,spec,active)=>{
    let fault='DENSITY_RUNTIME'
    function check(ok,code){
      if(!ok){fault=code;throw Error(code)}
    }
    try{
      const eye=()=>['x','y','z'].every((k,i)=>finite(point[i])&&same(own(arg,k)?.value,point[i]))
      check(eye(),'DENSITY_DRIFT')
      const snapshot=active.map(entry=>[entry,entry.sent,entry.received])
      check(world&&proto(world)===Class.prototype,'DENSITY_INSTANCE')
      const target=own(world,spec.field)?.value
      check(target&&typeof target==='object'&&target!==world&&target!==arg,'DENSITY_FIELD')
      const parent=proto(target),ctor=parent&&own(parent,'constructor')?.value
      check(parent&&parent!==Object.prototype&&typeof ctor==='function'&&
        own(ctor,'prototype')?.value===parent&&!own(target,spec.method),'DENSITY_METHOD')
      const fn=own(parent,spec.method)?.value
      check(typeof fn==='function'&&proto(fn)===ordinary&&fn.length===7,'DENSITY_METHOD')
      const value=apply(fn,target,[arg.x,arg.y,arg.z,0,-1,0,spec.limit])
      check(finite(value)&&value<=spec.limit,'DENSITY_RESULT')
      check(eye(),'DENSITY_DRIFT')
      check(snapshot.length===active.length&&snapshot.every(([entry,sent,received],i)=>
        entry===active[i]&&sent===entry.sent&&received===entry.received),'DENSITY_MESSAGES')
      return {hit:value>=0,inside:value===0,within:value>=0&&value<spec.threshold}
    }catch{throw Error(fault)}
  }
})()
