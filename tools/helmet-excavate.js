// One isolated world edit at the verified downward contact. No TSX execution.
// Match both the field change and the nearest rendered support to this edit.
(async (world, Class, arg, p, spec, error, timeout) => {
  const proto=Object.getPrototypeOf
  const unchanged=()=>['x','y','z'].every((key,k)=>Object.is(field(arg,key),p[k]))
  const original=contactHit
  ensure(unchanged()&&original&&contactSample.hit&&contactSample.above&&
    contactSample.upward&&contactSample.consistent,'EDIT_SUPPORT')
  const owner=proto(world)
  ensure(owner===Class.prototype,'EDIT_OWNER')
  const method=(key,count)=>{
    const fn=field(owner,key)
    ensure(!own(world,key)&&typeof fn==='function'&&(count<0||fn.length===count),'EDIT_METHOD')
    return fn
  }
  const cut=method(spec.edit,4),settle=method(spec.wait,-1)
  const target=field(world,densitySpec.field)
  const read=field(proto(target),densitySpec.method)
  const radius=densitySpec.eye
  ensure(finite(radius)&&radius>0&&radius<=8,'EDIT_RADIUS')
  // Extend the same vertical ray once, equally for both measurements. A
  // negative "no hit" is never counted as proof of a deeper surface.
  const reach=densitySpec.limit+4*radius
  const query=()=>{
    densityBusy=true
    try {
      const v=apply(read,target,[...p,0,-1,0,reach])
      ensure(finite(v)&&v>0&&v<=reach&&unchanged(),'EDIT_RAY')
      return v
    } finally {densityBusy=false}
  }
  const before=query()
  ensure(before<densitySpec.threshold,'EDIT_SUPPORT')
  const counts=()=>{
    const mesh=active.slice(0,pool),detail=active[pool]
    return [mesh.reduce((n,x)=>n+x.sent,0),pack,detail.sent,detail.received]
  }
  const baseline=counts()
  const starts=new Map(active.map(entry=>[entry,entry.sent]))
  const result=apply(cut,world,[p[0],p[1]-before,p[2],radius])
  ensure(Array.isArray(result)&&unchanged(),'EDIT_RESULT')
  // These notifications are one-way. Do not await a reply for them.
  ensure(active.every(entry=>entry.sent>starts.get(entry)),'EDIT_MESSAGES')
  ensure(query()>before,'EDIT_DENSITY')
  const upcoming=apply(settle,world,[])
  ensure(upcoming instanceof Promise,'EDIT_WAIT')
  await Promise.race([upcoming,error,timeout])
  ensure(!fault&&unchanged()&&field(world,densitySpec.field)===target&&
    field(proto(target),densitySpec.method)===read&&query()>before,'EDIT_DRIFT')
  contactHit=null
  inspect(world,Class,arg)
  const after=contactHit
  ensure(after&&contactSample.hit&&contactSample.above&&contactSample.consistent&&
    after.distance>original.distance+1e-6,'EDIT_GEOMETRY')
  ensure(after.geometry!==original.geometry&&after.stamp>baseline[1]&&after.stamp<=pack,
    'EDIT_REBUILD')
  const source=receipts.get(after.stamp)
  // Snapshot at receipt, not during final inspection. A prior queued answer
  // or a later send on this worker cannot certify the new center surface.
  ensure(source&&active.slice(0,pool).includes(source.entry)&&
    source.sent>starts.get(source.entry)+1&&source.received>starts.get(source.entry),'EDIT_REBUILD')
  const [meshSent,meshReceived,detailSent,detailReceived]=counts().map((v,i)=>v-baseline[i])
  ensure(meshSent>pool&&meshReceived>0&&detailSent>0&&
    active.every(entry=>entry.sent>entry.received),'EDIT_MESSAGES')
  return {calls:1,densityDeeper:true,geometryDeeper:true,replaced:true,
    meshSent,meshReceived,detailSent,detailReceived}
})
