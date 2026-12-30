// Only the private observer receives this handle. Scene code has no access
// to the plan. A pointer can reach a game action only through a trusted pair.
(function(plan,canvas,instance,slots,observer,THREE){
  'use strict'
  const stats={trusted:0,picks:0,highlights:0,restores:0,moves:0,arrivals:0,intermediate:0}
  const seen=new Set()
  let failure='',stage='PLAN',mode='idle',pointer=null,index=-1,submitted=0
  let initial,goal,hitId,item,before,after,priorType,watchId
  const require=ok=>{if(!ok)throw Error()}
  const fail=code=>{failure||=code;return failure}
  function work(code,f){
    return (...args)=>{
      if(failure)return failure
      stage=code
      try{return f(...args)}catch{return fail(stage)}
    }
  }
  const call=(k,...args)=>Reflect.apply(slots[k],instance,args)
  function values(record){
    require(record&&Object.getPrototypeOf(record)===Object.prototype)
    const fields=Object.values(record)
    require(Reflect.ownKeys(record).length===fields.length)
    return fields
  }
  const pair=a=>{require(a.length===2&&a.every(Number.isFinite));return a}
  const position=()=>pair(values(call(8)))
  const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1])
  const same=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i])
  function read(mesh){
    const {material:m,scale:s}=mesh
    const v=[s.x,s.y,s.z,m.emissive.r,m.emissive.g,m.emissive.b,m.emissiveIntensity]
    require(v.every(Number.isFinite))
    return v
  }
  function snapshot(){
    const visible=observer.current()[1]
    require(visible.size>=3)
    return new Map(Array.from(visible,m=>[m,read(m)]))
  }
  function verify(baseline){
    const frame=snapshot()
    for(const [mesh,value] of baseline)require(frame.has(mesh)&&same(value,frame.get(mesh)))
  }
  function glow(id,x,y){
    stage='GLOW'
    before=snapshot()
    // Independently cast a screen-space ray through the last submitted
    // spheres. A valid key that lights a different mesh must fail.
    const ray=new THREE.Raycaster()
    ray.setFromCamera(new THREE.Vector2(2*x-1,1-2*y),observer.current()[2])
    const [front]=ray.intersectObjects([...before.keys()],false)
    require(front)
    call(12,id)
    after=snapshot()
    const changed=[...before.keys()].filter(m=>!same(before.get(m),after.get(m)))
    require(changed.length===1)
    item=changed[0]
    require(front.object===item&&!seen.has(item))
    const a=before.get(item),b=after.get(item)
    require([0,1,2].every(i=>b[i]>a[i]&&a[i]>0)&&
      !same(a.slice(3,6),b.slice(3,6))&&b[6]>0)
    seen.add(item)
    hitId=id
    stats.highlights++
  }
  const inTransit=work('MOVE',()=>{
    if(mode==='closed'||stats.arrivals)return
    const here=position(),left=distance(here,goal)
    if(distance(here,initial)>1e-6&&left>1e-6&&left<distance(initial,goal))stats.intermediate=1
    watchId=requestAnimationFrame(inTransit)
  })
  const arrived=work('ARRIVAL',()=>{
    require(mode==='moving'&&stats.moves===1&&stats.arrivals===0&&stats.intermediate===1)
    require(same(position(),goal))
    stats.arrivals++
    submitted=observer.current()[0]
    mode='arrived'
  })
  function act(ev){
    const {left,top,width,height}=canvas.getBoundingClientRect()
    const a=(ev.clientX-left)/width,b=(ev.clientY-top)/height
    stage='TARGET'
    require(canvas.isConnected&&a>0&&a<1&&b>0&&b<1&&
      ev.clientX===plan.points[index][0]&&ev.clientY===plan.points[index][1])
    stage='PICK'
    // Invert the original portrait axes in CSS units, without rotating the
    // scene or moving the camera. Coordinates come from the event alone.
    const [kind,...fields]=values(call(1,left+width*(1-b),top+height*a,{left,top,width,height}))
    require(typeof kind==='string'&&kind.length>0)
    if(index!==0){
      require(fields.length===1&&fields[0]===plan.ids[index-1]&&(!priorType||priorType===kind))
      priorType=kind
      stats.picks++
      glow(fields[0],a,b)
      mode='lit'
    }else{
      require(kind!==priorType&&seen.size===3)
      goal=pair(fields)
      stats.picks++
      stage='MOVE'
      require(distance(initial,goal)>.04&&same(initial,position()))
      mode='moving'
      stats.moves++
      call(2,goal[0],goal[1],arrived)
      watchId=requestAnimationFrame(inTransit)
    }
  }
  function mouse(e,down){
    require(e.target===canvas&&e.isTrusted&&e.pointerType==='mouse'&&e.isPrimary&&
      e.button===0&&e.buttons===(down?1:0))
  }
  const down=work('POINTER',e=>{
    mouse(e,true)
    require(mode==='armed'&&pointer===null)
    pointer=[e.pointerId,e.clientX,e.clientY]
    mode='pressed'
  })
  const up=work('POINTER',e=>{
    mouse(e,false)
    require(mode==='pressed'&&same(pointer,[e.pointerId,e.clientX,e.clientY]))
    pointer=null
    submitted=observer.current()[0]
    stats.trusted++
    act(e)
  })
  const cancel=()=>fail('POINTER')
  const listeners=[['pointerdown',down],['pointerup',up],['pointercancel',cancel]]
  for(const [name,callback] of listeners)canvas.addEventListener(name,callback)

  async function displayed(phase){
    const until=performance.now()+30000
    while(!failure&&performance.now()<until){
      if(mode===phase&&observer.current()[0]>=submitted+2)return true
      await new Promise(resolve=>setTimeout(resolve,40))
    }
    return fail(mode==='moving'?'ARRIVAL':'DRAW')
  }
  return {
    arm:work('PLAN',i=>{
      require(mode==='idle'&&[1,2,3,0][stats.trusted]===i)
      require([1,2,8,12,13].every(k=>typeof slots[k]==='function'))
      stage='ACTOR'
      initial??=position()
      require(same(initial,position()))
      index=i
      mode='armed'
      return true
    }),
    async drawn(){
      if(failure)return failure
      if(!['lit','moving','arrived'].includes(mode))return fail('POINTER')
      const ok=await displayed(index===0?'arrived':'lit')
      if(ok!==true)return ok
      return work(index===0?'ARRIVAL':'GLOW',()=>{
        if(index===0)require(same(position(),goal)&&stats.arrivals===1)
        else verify(after)
        return true
      })()
    },
    async restore(){
      const ok=work('RESTORE',()=>{
        if(index===0){
          require(mode==='arrived'&&same(position(),goal))
          mode='finished'
        }else{
          require(mode==='lit')
          verify(after)
          call(13,hitId)
          verify(before)
          submitted=observer.current()[0]
          mode='reset'
        }
        return true
      })()
      if(ok!==true||index===0)return ok
      const drawn=await displayed('reset')
      if(drawn!==true)return drawn
      return work('RESTORE',()=>{
        verify(before)
        require(same(position(),initial))
        stats.restores++
        mode='idle'
        return true
      })()
    },
    summary:work('INPUT',()=>{
      require(mode==='finished'&&pointer===null&&seen.size===3&&same(position(),goal))
      return {...stats}
    }),
    stop(){
      for(const [name,callback] of listeners)canvas.removeEventListener(name,callback)
      if(watchId!==undefined)cancelAnimationFrame(watchId)
      mode='closed'
    }
  }
})
