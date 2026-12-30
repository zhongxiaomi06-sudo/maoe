// The projected page sets its phase immediately. Arrival is a separate check.
(function(bindings){
  'use strict'
  const {link,state,canvas,observer,original,kind,keys,equal,must,pair,position}=bindings
  const {items,scales,rooms}=link.data,person=items[4]
  const point=canvas.width===1366&&canvas.height===768?[747,495]:
    canvas.width===1920&&canvas.height===1080?[1050,699]:
      canvas.width===320&&canvas.height===180?[240,90]:
        canvas.width===400&&canvas.height===200?[300,100]:null
  const ref={current:Object.create(null)}
  let phase='new',failure='',pointer,goal,initial,distance,began,watch,token,arrival
  let glowing=false,recovered=false,walking=false,between=false
  const stats={trusted:0,picks:0,approaches:0,moves:0,restores:0,ended:0,arrivals:0}
  function attempt(fn){
    if(failure||phase==='closed')return
    try{return fn()}catch(e){
      failure=/^[A-Z_]{1,20}$/.test(e?.message)?e.message:'INPUT'
    }
  }
  function validate(){
    const draw=observer.sample()
    must(state.food&&state.key&&state.drink&&state.scale===scales[2]&&!state.locked&&
      state.next===person&&state.room===rooms[1]&&original(9)===rooms[1],'STATE')
    must(!draw.error&&!draw.contextLost&&draw.drawnMask===3&&draw.modelsDrawn===2,'ACTORS')
  }
  const delegate=(key,fn)=>{ref.current[keys[key]]=fn}
  delegate(3,id=>{
    validate()
    must(id===person&&!goal,'APPROACH')
    const target=original(3,id)
    goal=pair(target)
    initial=position()
    distance=Math.hypot(initial[0]-goal[0],initial[1]-goal[1])
    must(distance>1e-6,'DISTANCE')
    stats.approaches++
    return target
  })
  delegate(12,id=>{
    must(goal&&id===person&&state.locked&&!glowing,'MARK')
    original(12,id)
    glowing=true
  })
  delegate(13,id=>attempt(()=>{
    must(id===person&&glowing&&!recovered&&stats.ended===1&&!token,'RESTORE')
    original(13,id)
    recovered=true
    stats.restores++
  }))
  function progress(){
    attempt(()=>{
      const p=position()
      const d=Math.hypot(p[0]-goal[0],p[1]-goal[1])
      const frame=observer.current()[0]
      if(frame>began&&d>1e-6&&d<distance&&!equal(initial,p))between=true
      if(equal(p,goal)){
        must(between,'PATH')
        arrival=frame
      }else watch=requestAnimationFrame(progress)
    })
  }
  delegate(2,(x,z)=>{
    must(glowing&&token&&!walking&&state.locked&&equal([x,z],goal),'MOVE')
    began=observer.current()[0]
    original(2,x,z)
    walking=true
    stats.moves++
    watch=requestAnimationFrame(progress)
  })
  function timer(fn,ms){
    must(glowing&&!walking&&!token&&ms===180&&typeof fn==='function','TIMER')
    token=setTimeout(()=>{token=null;attempt(fn)},ms)
  }
  function finish(value){
    validate()
    must(typeof value==='string'&&value.length>0&&walking&&token&&stats.ended===0&&
      equal(position(),initial),'PHASE')
    stats.ended++
  }
  function deny(){throw Error('BRANCH')}
  function check(e,down){
    must(e.target===canvas&&e.isPrimary&&e.isTrusted&&e.pointerType==='mouse'&&
      e.button===0&&e.buttons===(down?1:0)&&equal(point,[e.clientX,e.clientY]),'POINTER')
  }
  const down=e=>attempt(()=>{
    must(phase==='armed','ORDER')
    validate()
    check(e,true)
    pointer=e.pointerId
    phase='down'
  })
  const up=e=>attempt(()=>{
    must(phase==='down'&&pointer===e.pointerId,'ORDER')
    check(e,false)
    stats.trusted++
    phase='walking'
    const {left,top,width,height}=canvas.getBoundingClientRect()
    const u=(e.clientX-left)/width,v=(e.clientY-top)/height
    const pick=original(1,left+width*(1-v),top+height*u,{left,top,width,height})
    must(pick&&Object.getPrototypeOf(pick)===Object.prototype&&Reflect.ownKeys(pick).length===2&&
      equal(Object.values(pick),[kind,person]),'PICK')
    stats.picks++
    const action=link.bind(ref,state.locked,v=>{state.locked=v},state.food,deny,
      state.key,deny,state.drink,deny,state.scale,deny,state.room,
      deny,deny,finish,deny,deny,deny,timer)
    action(Object.values(pick)[1])
    must(stats.ended===1&&token&&!recovered&&walking,'SUBMIT')
  })
  const cancel=()=>{failure='CANCEL'}
  const listeners=[['pointerdown',down],['pointerup',up],['pointercancel',cancel]]
  function intact(){
    return attempt(()=>{
      validate()
      return phase==='done'&&stats.ended===1&&between&&equal(position(),goal)&&recovered&&!token
    })===true
  }
  return {
    arm:()=>attempt(()=>{
      must(phase==='new'&&point&&canvas.isConnected,'PLAN')
      validate()
      for(const [name,fn] of listeners)canvas.addEventListener(name,fn)
      phase='armed'
      return point
    }),
    async settled(){
      const deadline=performance.now()+30000
      while(!failure&&performance.now()<deadline){
        if(arrival&&recovered&&observer.current()[0]>=arrival+8){
          phase='done'
          if(!intact())return failure||'AFTER'
          stats.arrivals++
          return {...stats}
        }
        await new Promise(resolve=>setTimeout(resolve,50))
      }
      return failure||'TIMEOUT'
    },
    intact,
    stop(){
      phase='closed'
      clearTimeout(token)
      if(watch!==undefined)cancelAnimationFrame(watch)
      for(const [name,fn] of listeners)canvas.removeEventListener(name,fn)
      ref.current=null
    }
  }
})
