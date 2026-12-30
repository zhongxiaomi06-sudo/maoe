// Only bound in the private observer after checking the page projection.
(function(ids,canvas,instance,slots,observer,THREE,link){
  'use strict'
  const {items,scales,rooms,slots:keys}=link.data
  const route=[1,2,0,1,2]
  const stats={trusted:0,picks:0,approaches:0,moves:0,restores:0,rejected:0,resizes:0,removed:0,arrivals:0}
  let index=0,failure='',phase='idle',point,pressed,goal,subject,token,baseline,lit,notice
  let mesh,initial,committed,walked=false,unlit=0,kind,keyMesh,keyScene
  let inBetween=false,watch=null,since=0,travelGoal
  const state={locked:false,food:false,key:false,drink:false,scale:scales[0],room:rooms[0],next:items[0]}
  const original=(k,...args)=>Reflect.apply(slots[k],instance,args)
  const must=(ok,code)=>{if(!ok)throw Error(code)}
  function attempt(fn){
    if(failure)return failure
    try{return fn()}catch(e){
      failure=/^[A-Z_]{2,22}$/.test(e.message)?e.message:'DRIVER'
      return failure
    }
  }
  const equal=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i])
  const pair=p=>{
    must(p&&Object.getPrototypeOf(p)===Object.prototype&&Reflect.ownKeys(p).length===2&&
      Number.isFinite(p.x)&&Number.isFinite(p.z),'POSITION')
    return [p.x,p.z]
  }
  const position=()=>pair(original(8))
  const meshes=()=>observer.current()[1]
  const read=m=>[...m.scale.toArray(),...m.material.emissive.toArray(),m.material.emissiveIntensity]
  const locate=id=>{
    const found=[...meshes()].filter(m=>Object.values(m.userData).includes(id))
    must(found.length===1,'VISIBLE')
    return found[0]
  }
  function scale(){
    const root=observer.actor()
    must(root?.isObject3D&&root.parent,'MODEL')
    const v=new THREE.Vector3().setFromMatrixScale(root.matrixWorld)
    must(v.x>0&&Number.isFinite(v.x),'SCALE')
    return v.x
  }
  const base=scale()
  // Keep the actual sphere even when its id is dropped or it stops drawing.
  function removed(){
    let visible=true,o=keyMesh
    while(o){
      if(!o.visible)visible=false
      if(o===keyScene)return !visible
      o=o.parent
    }
    return true
  }
  function movement(){
    if(phase==='closed'||failure||inBetween)return
    attempt(()=>{
      const frame=observer.current()[0]
      if(frame>since){
        const here=position()
        const left=Math.hypot(goal[0]-here[0],goal[1]-here[1])
        if(!equal(here,initial)&&left>1e-6&&left<travelGoal){
          inBetween=true
          return
        }
      }
      watch=requestAnimationFrame(movement)
    })
  }
  const ref={current:Object.create(null)}
  function delegate(k,fn){ref.current[keys[k]]=fn}
  delegate(3,id=>{
    must(id===subject&&!state.locked&&!goal,'APPROACH')
    const p=original(3,id)
    goal=pair(p)
    initial=position()
    must(!equal(initial,goal),'SAME_GOAL')
    stats.approaches++
    return p
  })
  delegate(12,id=>{
    must(id===subject&&state.locked&&goal&&!lit,'HIGHLIGHT')
    baseline=read(mesh)
    original(12,id)
    lit=read(mesh)
    must(lit.slice(0,3).every((x,i)=>x>baseline[i])&&lit[6]>0&&
      !equal(lit.slice(3,6),baseline.slice(3,6)),'HIGHLIGHT')
  })
  // The page intentionally swallows restoration errors. Observe the call
  // inside that boundary so a failed restore cannot appear successful.
  delegate(13,id=>attempt(()=>{
    must(id===subject&&lit&&walked&&committed&&!unlit,'RESTORE')
    if(index!==3)must(equal(read(mesh),lit),'HIGHLIGHT')
    original(13,id)
    if(!(index===3&&state.key))must(equal(read(mesh),baseline),'RESET')
    unlit=observer.current()[0]
    stats.restores++
  }))
  delegate(2,(x,z)=>{
    must(state.locked&&lit&&token&&!walked&&equal([x,z],goal),'WALK')
    since=observer.current()[0]
    travelGoal=Math.hypot(x-initial[0],z-initial[1])
    inBetween=false
    original(2,x,z)
    watch=requestAnimationFrame(movement)
    walked=true
    stats.moves++
  })
  delegate(4,value=>{
    must(walked&&!state.locked&&((index===2&&value===scales[1])||
      (index===4&&value===scales[2])),'RESIZE')
    original(4,value)
    stats.resizes++
  })
  delegate(5,()=>{
    must(walked&&!state.locked&&index===3&&!stats.removed,'KEY')
    keyMesh=mesh
    keyScene=mesh
    while(keyScene.parent)keyScene=keyScene.parent
    must(keyScene.isScene===true&&!removed(),'KEY')
    original(5)
    stats.removed++
  })
  function timer(fn,ms){
    must(ms===180&&lit&&!walked&&!token,'TIMER')
    token=setTimeout(()=>{
      token=null
      if(phase!=='closed')attempt(fn)
    },ms)
  }
  function feedback(accepted){
    return message=>{
      must(accepted===(index>=2)&&!notice&&message.length&&walked&&!state.locked,'FEEDBACK')
      notice=accepted?'ok':'no'
      if(!accepted)stats.rejected++
    }
  }
  function set(field){
    return v=>{state[field]=v}
  }
  function forbid(){throw Error('STAGE')}
  function verify(){
    must(!state.locked&&state.food===(index>=2)&&state.key===(index>=3)&&
      state.drink===(index===4)&&state.scale===scales[index===4?2:index>=2?1:0]&&
      state.next===items[Math.max(0,index-1)]&&state.room===rooms[0]&&original(9)===rooms[0],'STATE')
  }
  function act(e){
    const {left,top,width,height}=canvas.getBoundingClientRect()
    const x=(e.clientX-left)/width,y=(e.clientY-top)/height
    const ray=new THREE.Raycaster()
    ray.setFromCamera(new THREE.Vector2(2*x-1,1-2*y),observer.current()[2])
    must(ray.intersectObjects([...meshes()],false)[0]?.object===mesh,'FRONT')
    const result=original(1,left+width*(1-y),top+height*x,{left,top,width,height})
    must(result&&Object.getPrototypeOf(result)===Object.prototype&&
      Reflect.ownKeys(result).length===2&&Object.values(result)[1]===subject,'PICK')
    const type=Object.values(result)[0]
    must(typeof type==='string'&&type.length&&(!kind||kind===type),'PICK')
    kind=type
    stats.picks++
    const handler=link.bind(ref,state.locked,set('locked'),state.food,set('food'),
      state.key,set('key'),state.drink,set('drink'),state.scale,set('scale'),state.room,
      forbid,set('next'),forbid,feedback(false),feedback(true),forbid,timer)
    handler(Object.values(result)[1])
    must(walked&&notice&&token&&equal(position(),initial),'IMMEDIATE')
    verify()
    committed=true
  }
  function checkMouse(e,down){
    must(e.target===canvas&&e.isPrimary&&e.isTrusted&&e.pointerType==='mouse'&&
      e.button===0&&e.buttons===(down?1:0)&&equal(point,[e.clientX,e.clientY]),'POINTER')
  }
  const start=e=>attempt(()=>{
    must(phase==='armed','ORDER')
    checkMouse(e,true)
    pressed=e.pointerId
    phase='down'
  })
  const end=e=>attempt(()=>{
    must(phase==='down'&&e.pointerId===pressed,'ORDER')
    checkMouse(e,false)
    stats.trusted++
    phase='moving'
    act(e)
  })
  const cancel=()=>{failure='CANCEL'}
  const listeners=[['pointerdown',start],['pointerup',end],['pointercancel',cancel]]
  for(const [name,fn] of listeners)canvas.addEventListener(name,fn)
  return {
    arm:()=>attempt(()=>{
      must(phase==='idle'&&index<route.length&&equal(items.slice(0,3),ids)&&
        equal(Object.keys(instance),keys)&&!token,'PLAN')
      subject=ids[route[index]]
      mesh=locate(subject)
      const p=new THREE.Vector3().setFromMatrixPosition(mesh.matrixWorld).project(observer.current()[2])
      const r=canvas.getBoundingClientRect()
      must(canvas.isConnected&&Math.abs(p.z)<1&&Math.abs(p.x)<1&&Math.abs(p.y)<1,'PROJECTION')
      point=[Math.round(r.left+r.width*(1+p.x)/2),Math.round(r.top+r.height*(1-p.y)/2)]
      phase='armed'
      walked=committed=false
      unlit=0
      goal=lit=notice=null
      return point
    }),
    async settled(){
      if(failure)return failure
      if(phase!=='moving')return 'ORDER'
      const deadline=performance.now()+27000
      let landed=0
      while(!failure&&performance.now()<deadline){
        const done=attempt(()=>{
          if(!unlit||!equal(position(),goal))return false
          const frame=observer.current()[0]
          landed||=frame
          if(frame<Math.max(unlit,landed)+4)return false
          verify()
          must(inBetween,'TRAVEL')
          if(index!==3)must(equal(baseline,read(mesh)),'RESET')
          must(stats.restores===index+1&&committed,'SUBMIT')
          if(state.key)must(removed()&&!meshes().has(keyMesh)&&
            ![...meshes()].some(m=>Object.values(m.userData).includes(items[1])),'REMOVE')
          const ratio=scale()/base
          must(index===4?ratio<.99:index>=2?ratio>1.01:Math.abs(1-ratio)<.005,'SIZE')
          stats.arrivals++
          index++
          phase='idle'
          return true
        })
        if(done)return done
        await new Promise(resolve=>setTimeout(resolve,50))
      }
      return failure||(unlit?'ARRIVAL':'RESTORE')
    },
    summary:()=>attempt(()=>{
      must(phase==='idle'&&index===5&&!token&&stats.arrivals===5,'SUMMARY')
      return {...stats}
    }),
    stop(){
      phase='closed'
      for(const [name,fn] of listeners)canvas.removeEventListener(name,fn)
      clearTimeout(token)
      if(watch!==null)cancelAnimationFrame(watch)
      ref.current=null
    }
  }
})
