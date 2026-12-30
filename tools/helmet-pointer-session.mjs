// Host boundary for an isolated, newly mounted drag target. The four
// handlers run synchronously. Only a normal physical release may deliver
// the pair of measured values, after the original handler's own cleanup.
// The host owns this element exclusively and disposes it before unmount.
const mounted=new WeakSet()
export function pointerSession(node, install, commit, ownCapture=false){
  if(!(node instanceof HTMLElement)||node.ownerDocument!==document||!node.isConnected||
    mounted.has(node)||typeof install!=='function'||typeof commit!=='function'||
    typeof ownCapture!=='boolean')
    throw Error('SESSION_INPUT')
  const callbacks=new Map()
  const names=['pointerdown','pointermove','pointerup','pointercancel']
  const lifetime=new AbortController()
  let active=null, gate=null, disposed=false, ready=false
  const listen=(type,listener)=>{
    if(ready||disposed||!names.includes(type)||callbacks.has(type)||typeof listener!=='function')
      throw Error('SESSION_BINDING')
    callbacks.set(type,listener)
  }
  function transfer(...args){
    const current=gate
    // Even a handler retaining this function cannot use it outside release.
    if(!current||disposed||args.length!==2||!node.isConnected)return
    if(current.used){current.invalid=true;return}
    current.used=true
    current.values=args
  }
  function release(id){
    if(node.hasPointerCapture(id))node.releasePointerCapture(id)
  }
  function cancel(event){
    const held=active
    if(!held)return
    active=null
    gate=null
    // A lost capture or focus change must release local state too. Invoke
    // cleanup directly without dispatching an invented pointer to the DOM.
    const e=event?.type==='pointercancel'?event:
      new PointerEvent('pointercancel',{pointerId:held.pointerId,
        pointerType:held.pointerType,clientX:held.clientX,clientY:held.clientY})
    try{callbacks.get('pointercancel').call(node,e)}
    finally{release(held.pointerId)}
  }
  function abandon(){
    if(gate)gate.invalid=true
    cancel()
  }
  function escape(e){
    if(disposed||!active||!e.isTrusted||e.key!=='Escape'||e.repeat)return
    // A rejected press or a capture lost before the first move does not
    // own the keyboard. Clear any stale drag without consuming the key.
    if(node.isConnected&&node.hasPointerCapture(active.pointerId)){
      e.preventDefault()
      e.stopPropagation()
    }
    abandon()
  }
  // Capture can be released before the first motion. In that case there
  // need not be a lostpointercapture event on this node.
  function outside(e){
    if(active&&e.isTrusted&&active.pointerId===e.pointerId&&active.pointerType===e.pointerType&&
        (!node.hasPointerCapture(e.pointerId)||!e.composedPath().includes(node)))abandon()
  }
  function handle(e){
    if(disposed||!e.isTrusted||e.currentTarget!==node)return
    if(e.type==='pointerdown'){
      if(active||gate||!e.isPrimary||e.button!==0||!(e.buttons&1))return
      active=e
      try{
        callbacks.get(e.type).call(node,e)
        if(!active)return
        // When the original handler owns capture, an early locked-item
        // return must not be turned into a drag by the host.
        if(!ownCapture&&!node.hasPointerCapture(e.pointerId))node.setPointerCapture(e.pointerId)
        if(!node.hasPointerCapture(e.pointerId))abandon()
      }catch(error){abandon();throw error}
      return
    }
    if(!active||active.pointerId!==e.pointerId||active.pointerType!==e.pointerType)return
    if(e.type==='pointercancel'||e.type==='lostpointercapture'||!e.isPrimary||
        !node.isConnected){cancel(e);return}
    if(e.type==='pointermove'){
      if(!(e.buttons&1)||!node.hasPointerCapture(e.pointerId)){abandon();return}
      active=e
      try{callbacks.get(e.type).call(node,e)}catch(error){abandon();throw error}
      return
    }
    if(e.type!=='pointerup'||e.button!==0||e.buttons!==0||!node.hasPointerCapture(e.pointerId)){
      abandon()
      return
    }
    active=null
    const token=gate={used:false,invalid:false}
    try{callbacks.get('pointerup').call(node,e)}
    finally{gate=null;release(e.pointerId)}
    if(token.used&&!token.invalid&&!disposed&&node.isConnected)commit(...token.values)
  }
  function dispose(){
    if(disposed)return
    disposed=true
    try{abandon()}finally{
      lifetime.abort()
      callbacks.clear()
      mounted.delete(node)
    }
  }
  mounted.add(node)
  try{
    install(listen,transfer)
    ready=true
    if(callbacks.size!==4||callbacks.get('pointerup')!==callbacks.get('pointercancel')||
        new Set(callbacks.values()).size!==3)throw Error('SESSION_BINDING')
    const opts={signal:lifetime.signal}
    for(const name of [...names,'lostpointercapture'])node.addEventListener(name,handle,opts)
    for(const name of ['pointermove','pointerup','pointercancel'])
      window.addEventListener(name,outside,{...opts,capture:true})
    window.addEventListener('keydown',escape,{...opts,capture:true})
    window.addEventListener('blur',abandon,opts)
    window.addEventListener('pagehide',abandon,opts)
    document.addEventListener('visibilitychange',()=>{if(document.hidden)abandon()},opts)
  }catch(error){dispose();throw error}
  return dispose
}
