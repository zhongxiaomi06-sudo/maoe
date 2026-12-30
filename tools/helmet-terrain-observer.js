// Installed before the one verified host, in a disposable offline context.
// IDs, object graphs, coordinates and typed buffers never leave the page.
(allowed => {
  'use strict'
  const own=Object.getOwnPropertyDescriptor,values=Object.values,keys=Reflect.ownKeys
  const finite=Number.isFinite,int=Number.isSafeInteger,apply=Reflect.apply
  const W=Worker,post=W.prototype.postMessage,stop=W.prototype.terminate
  const pool=Math.min(4,Math.max(2,navigator.hardwareConcurrency-1))
  const active=[],packets=new WeakMap()
  let started=false,closed=false,lib,fault='',volume=0,pack=0,rejectFault,finishLoad
  function pin(obj,key,value){
    Object.defineProperty(obj,key,{value,configurable:false,writable:false})
  }
  function report(c){fault ||= c;rejectFault?.(Error(fault))}
  function fail(c){report(c);throw Error(fault)}
  const ensure=(ok,c)=>{if(!ok)fail(c)}
  const field=(o,k)=>own(o,k)?.value
  function receive(data,stamp,depth,budget){
    if(!data||typeof data!=='object')return
    ensure(++budget.count<=128&&depth<=4,'TERRAIN_LIMIT')
    if(ArrayBuffer.isView(data)||data instanceof ArrayBuffer){
      const buffer=data instanceof ArrayBuffer?data:data.buffer
      ensure(buffer instanceof ArrayBuffer,'TERRAIN_LIMIT')
      if(!budget.buffers.has(buffer))volume+=buffer.byteLength
      budget.buffers.add(buffer)
      ensure(volume<=192*1024*1024,'TERRAIN_LIMIT')
      if(stamp)packets.set(data,stamp)
      return
    }
    const list=keys(data)
    ensure(list.length<=64,'TERRAIN_LIMIT')
    for(const key of list)receive(field(data,key),stamp,depth+1,budget)
  }
  function controlled(url){
    const mesh=active.length<pool
    ensure(started&&!closed&&new.target===controlled&&arguments.length===1&&
      active.length<=pool&&url===allowed[mesh?0:1],'TERRAIN_ORDER')
    const w=new W(url),entry={w,sent:0,received:0}
    active.push(entry)
    for(const key of ['error','messageerror'])w.addEventListener(key,()=>report('TERRAIN_THREAD'))
    w.addEventListener('message',e=>{
      if(!e.isTrusted||closed||++entry.received>entry.sent){report('TERRAIN_MESSAGES');return}
      receive(e.data,mesh?++pack:0,0,{count:0,buffers:new Set()})
    },true)
    pin(w,'postMessage',function(...args){
      ensure(this===w&&!closed&&++entry.sent<=2048,'TERRAIN_LIMIT')
      return apply(post,w,args)
    })
    return w
  }
  for(const k of ['localStorage','sessionStorage','indexedDB','caches'])pin(window,k,undefined)
  pin(window,'Worker',controlled)
  pin(W.prototype,'constructor',controlled)
  pin(window,'__maoeTerrainLink',api=>{
    ensure(!lib&&!started&&Object.isFrozen(api)&&typeof api.Vector3==='function','TERRAIN_LINK')
    lib=api
  })

  function geometry(g,used){
    ensure(g instanceof lib.BufferGeometry&&g.isBufferGeometry,'TERRAIN_GEOMETRY')
    const a=g.attributes,attrs=values(a)
    ensure(attrs.length===3&&attrs.includes(a.position)&&attrs.includes(a.normal)&&
      a.position!==a.normal,'TERRAIN_ATTRIBUTE')
    const n=a.position.count,m=g.index?.count
    ensure(int(n)&&n>=3&&n<=500000&&int(m)&&m>=3&&m%3===0&&m<=3000000,'TERRAIN_SIZE')
    ensure(attrs.every(t=>t instanceof lib.BufferAttribute&&t.itemSize===3&&
      t.count===n&&t.array instanceof Float32Array&&t.array.length===3*n)&&
      g.index instanceof lib.BufferAttribute&&g.index.itemSize===1&&
      g.index.array instanceof Uint32Array&&g.index.array.length===m,'TERRAIN_ATTRIBUTE')
    const arrays=attrs.map(t=>t.array).concat(g.index.array),id=packets.get(arrays[0])
    ensure(id&&!used.has(id)&&new Set(arrays.map(t=>t.buffer)).size===4&&
      arrays.every(t=>packets.get(t)===id&&t.buffer instanceof ArrayBuffer&&
        !t.buffer.resizable&&t.byteOffset===0&&t.byteLength===t.buffer.byteLength),'TERRAIN_ORIGIN')
    used.add(id)
    const vec=v=>v instanceof lib.Vector3&&finite(v.x)&&finite(v.y)&&finite(v.z)
    const box=g.boundingBox,sphere=g.boundingSphere
    ensure(box instanceof lib.Box3&&vec(box.min)&&vec(box.max)&&!box.isEmpty()&&
      sphere instanceof lib.Sphere&&vec(sphere.center)&&finite(sphere.radius)&&
      sphere.radius>0,'TERRAIN_BOUNDS')
    ensure(attrs.every(t=>t.array.every(finite)),'TERRAIN_NUMBER')
    const p=a.position.array,i=g.index.array
    ensure(i.every(j=>j<n),'TERRAIN_INDEX')
    let area=false
    for(let j=0;j<m&&!area;j+=3){
      const l=i[j]*3,q=i[j+1]*3,r=i[j+2]*3
      const x=p[q]-p[l],y=p[q+1]-p[l+1],z=p[q+2]-p[l+2]
      const u=p[r]-p[l],v=p[r+1]-p[l+1],w=p[r+2]-p[l+2]
      area=x*v!==u*y||y*w!==z*v||z*u!==x*w
    }
    ensure(area,'TERRAIN_FLAT')
    return [n,m/3]
  }
  function inspect(world,Class){
    ensure(world instanceof Class,'TERRAIN_INSTANCE')
    const list=keys(world).map(k=>field(world,k)).filter(v=>v instanceof lib.Group)
    ensure(list.length===1&&list[0].visible===true,'TERRAIN_GROUP')
    const group=list[0],children=group.children
    ensure(Array.isArray(children)&&children.length<=4096,'TERRAIN_LIMIT')
    const used=new Set()
    let visible=0,hidden=0,vertices=0,triangles=0
    for(const child of children){
      if(!(child instanceof lib.Mesh))continue
      ensure(child.parent===group,'TERRAIN_GROUP')
      if(!child.visible||!child.material?.visible){hidden++;continue}
      const [n,t]=geometry(child.geometry,used)
      vertices+=n
      triangles+=t
      visible++
    }
    ensure(visible>0,'TERRAIN_EMPTY')
    return {visible,hidden,vertices,triangles}
  }
  pin(window,'__maoeTerrainLoaded',()=>{
    ensure(started&&!closed&&active.length===pool+1&&finishLoad,'TERRAIN_ORDER')
    finishLoad()
    finishLoad=null
  })
  pin(window,'__maoeTerrainRun',async (roles,point)=>{
    let answer,timer
    try{
      ensure(!started&&lib&&window.__maoeHostProbe(roles)==='OK','TERRAIN_HOST')
      const Class=window.MAOECore[roles[1]],factory=window.MAOECore[roles[2]]
      const buffer=new DataView(new ArrayBuffer(24))
      for(let i=0;i<24;i++)buffer.setUint8(i,Number.parseInt(point.slice(i*2,i*2+2),16))
      const p=[0,8,16].map(i=>buffer.getFloat64(i,false))
      ensure(p.every(finite),'TERRAIN_POSITION')
      const arg=new lib.Vector3(...p)
      const error=new Promise((_,reject)=>{rejectFault=reject})
      const loaded=new Promise(resolve=>{finishLoad=resolve})
      started=true
      const future=factory(arg)
      ensure(future instanceof Promise,'TERRAIN_FACTORY')
      const timeout=new Promise((_,reject)=>{
        timer=setTimeout(()=>{fault||='TERRAIN_READY_TIMEOUT';reject(Error(fault))},60000)
      })
      const world=await Promise.race([future,timeout,error])
      ensure(active.length===pool+1,'TERRAIN_ORDER')
      // The optional decoration thread can still be fetching at world readiness.
      await Promise.race([loaded,timeout,error])
      ensure(!fault&&window.__maoeHostProbe(roles)==='OK','TERRAIN_HOST')
      const sample=inspect(world,Class)
      const mesh=active.slice(0,pool),detail=active[pool]
      const sent=mesh.reduce((n,x)=>n+x.sent,0)
      ensure(pack>0&&pack<=sent&&sample.visible<=pack,'TERRAIN_MESSAGES')
      answer={pool,sent,received:pack,detailSent:detail.sent,detailReceived:detail.received,
        bytes:volume,...sample}
    }catch{fault||='TERRAIN_FACTORY'}
    finally{
      rejectFault=null
      clearTimeout(timer)
      closed=true
      for(const {w} of active)apply(stop,w,[])
    }
    return fault?{code:fault}:answer
  })
})
