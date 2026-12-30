// Continue in the very same room after the consumables listener is detached.
(function(bindings){
  'use strict'
  const {link,state,canvas,observer,original,kind,keys,equal,must,pair,position}=bindings
  const {items,scales,rooms}=link.data,door=items[3],destination=items[4]
  const stats={trusted:0,picks:0,approaches:0,moves:0,restores:0,opened:0,entered:0,secondModel:0}
  const ref={current:Object.create(null)}
  const point=canvas.width===1366&&canvas.height===768?[702,282]:
    canvas.width===1920&&canvas.height===1080?[988,399]:
      canvas.width===320&&canvas.height===180?[160,90]:
        canvas.width===400&&canvas.height===200?[200,100]:null
  let phase='idle',pressed,goal,initial,activated=false,reported=false,failed=''
  let restoreToken=null,enterToken=null,panel,enteredFrame,registered
  function protect(fn){
    if(failed||phase==='closed')return
    try{return fn()}catch(error){
      failed=/^[A-Z_]{1,22}$/.test(error?.message)?error.message:'DRIVER'
    }
  }
  function before(){
    must(!state.locked&&state.food&&state.key&&state.drink&&state.scale===scales[2]&&
      state.next===door&&state.room===rooms[0]&&original(9)===rooms[0],'BEFORE')
    must(observer.sample().drawnMask===1,'FIRST')
  }
  function delegate(n,fn){ref.current[keys[n]]=fn}
  delegate(3,id=>{
    before()
    must(id===door&&!goal,'APPROACH')
    const p=original(3,id)
    goal=pair(p)
    initial=position()
    must(!equal(initial,goal),'SAME_GOAL')
    stats.approaches++
    return p
  })
  delegate(12,id=>{
    must(goal&&id===door&&state.locked&&!activated,'GLOW')
    original(12,id)
    activated=true
  })
  // No assumption that the door is registered as a glowing sphere.
  delegate(13,id=>protect(()=>{
    must(id===door&&activated&&stats.opened===1&&!stats.restores&&!stats.entered,'RESTORE')
    original(13,id)
    stats.restores++
  }))
  delegate(2,(x,z)=>{
    must(state.locked&&activated&&restoreToken&&!stats.moves&&equal([x,z],goal),'WALK')
    original(2,x,z)
    stats.moves++
  })
  delegate(6,()=>{
    before()
    must(stats.moves===1&&!stats.opened&&equal(position(),initial),'OPEN')
    let scene=observer.actor()
    while(scene.parent)scene=scene.parent
    must(scene.isScene===true,'SCENE')
    const candidates=new Map()
    scene.traverseVisible(o=>{if(o.isMesh)candidates.set(o,o.position.x)})
    original(6)
    const changed=[...candidates].filter(([o,x])=>Number.isFinite(o.position.x)&&
      Number.isFinite(x)&&Math.abs(o.position.x-x)>1e-6)
    must(changed.length===1,'PANEL')
    panel=changed[0][0]
    stats.opened++
  })
  function hidden(){
    for(let o=panel;o;o=o.parent)if(!o.visible)return true
    return false
  }
  delegate(7,()=>{
    before()
    must(stats.opened===1&&stats.restores===1&&!stats.entered&&!hidden(),'ENTER')
    must(performance.now()-registered>=615,'EARLY')
    original(7)
    must(original(9)===rooms[1]&&hidden(),'SWITCH')
    enteredFrame=observer.current()[0]
    stats.entered++
  })
  function timer(fn,ms){
    must(typeof fn==='function','TIMER')
    if(ms===180){
      must(!restoreToken&&activated&&!stats.moves,'FLASH_TIMER')
      restoreToken=setTimeout(()=>{restoreToken=null;protect(fn)},ms)
    }else{
      must(ms===620&&stats.opened===1&&!enterToken&&!stats.entered,'ENTRY_TIMER')
      registered=performance.now()
      enterToken=setTimeout(()=>{enterToken=null;protect(fn)},ms)
    }
  }
  function tip(text,ms){
    must(stats.entered===1&&!reported&&state.room===rooms[1]&&state.next===destination&&
      typeof text==='string'&&text.length>0&&Number.isFinite(ms)&&ms>0,'TIP')
    reported=true
  }
  const set=field=>value=>{state[field]=value}
  function reject(){throw Error('BRANCH')}
  function check(e,down){
    must(e.target===canvas&&e.isTrusted&&e.isPrimary&&e.pointerType==='mouse'&&
      e.button===0&&e.buttons===(down?1:0)&&equal([e.clientX,e.clientY],point),'POINTER')
  }
  const down=e=>protect(()=>{
    must(phase==='armed','ORDER')
    check(e,true)
    phase='down'
    pressed=e.pointerId
  })
  const up=e=>protect(()=>{
    must(phase==='down'&&pressed===e.pointerId,'ORDER')
    check(e,false)
    phase='opening'
    stats.trusted++
    const {left,top,width,height}=canvas.getBoundingClientRect()
    const x=(e.clientX-left)/width,y=(e.clientY-top)/height
    const hit=original(1,left+width*(1-y),top+height*x,{left,top,width,height})
    must(hit&&Object.getPrototypeOf(hit)===Object.prototype&&Reflect.ownKeys(hit).length===2&&
      equal(Object.values(hit),[kind,door]),'PICK')
    stats.picks++
    const handler=link.bind(ref,state.locked,set('locked'),state.food,reject,
      state.key,reject,state.drink,reject,state.scale,reject,state.room,
      set('room'),set('next'),reject,reject,reject,tip,timer)
    handler(Object.values(hit)[1])
    must(stats.opened===1&&restoreToken&&enterToken&&!stats.entered&&!reported,'IMMEDIATE')
  })
  const cancel=()=>{failed='CANCEL'}
  const events=[['pointerdown',down],['pointerup',up],['pointercancel',cancel]]
  function intact(){
    const draw=observer.sample()
    return phase==='outside'&&!failed&&!state.locked&&state.key&&state.food&&state.drink&&
      state.scale===scales[2]&&state.next===destination&&state.room===rooms[1]&&
      original(9)===rooms[1]&&hidden()&&!draw.error&&!draw.contextLost&&
      draw.loadedMask===3&&draw.drawnMask===3&&draw.modelsDrawn===2&&
      reported&&!restoreToken&&!enterToken
  }
  return {
    arm:()=>protect(()=>{
      before()
      must(phase==='idle'&&point&&canvas.isConnected,'PLAN')
      for(const [name,fn] of events)canvas.addEventListener(name,fn)
      phase='armed'
      return point
    }),
    async settled(){
      const end=performance.now()+30000
      while(performance.now()<end&&!failed){
        if(reported&&observer.current()[0]>=enteredFrame+42){
          phase='outside'
          if(observer.sample().drawnMask!==3)return 'SECOND'
          if(!intact())return 'AFTER'
          stats.secondModel++
          return {...stats}
        }
        await new Promise(resolve=>setTimeout(resolve,50))
      }
      return failed||'TIMEOUT'
    },
    intact,
    stop(){
      phase='closed'
      for(const [name,fn] of events)canvas.removeEventListener(name,fn)
      clearTimeout(restoreToken)
      clearTimeout(enterToken)
      ref.current=null
    }
  }
})
