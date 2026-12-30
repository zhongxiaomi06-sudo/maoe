// Desktop binding. Only the scene factory and original matched actions decide play.
import * as THREE from 'three'
import {GLTFLoader} from './examples/jsm/loaders/GLTFLoader.js'
import {make} from './scene.js'

const paths=__ROUTES__, actions=__ACTIONS__
const surface=__PLATFORM__
const instrument=__OBSERVER__
const paint=__PAINT__
const decorate=__DECORATE__
const sightline=__SIGHTLINE__
const {items,scales,rooms,slots:keys}=actions.data
const $=id=>document.getElementById(id)
const book=document.body, stage=$('stage'), tip=$('tip')
const signal=name=>window.dispatchEvent(new CustomEvent('garden-step',{detail:name}))
const must=(value,reason='STATE')=>{if(!value)throw Error(reason)}
const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve))
const pause=t=>new Promise(resolve=>setTimeout(resolve,t))
function show(section){
  book.dataset.page=section
  for(const id of ['cover','loading','failure','result'])$(id).hidden=section!==id
  $('controls').hidden=section!=='play'
  if(section==='cover')$('start').focus({preventScroll:true})
  if(section==='result')$('again').focus({preventScroll:true})
}
function message(text,tone='note'){
  tip.textContent=text
  tip.dataset.tone=tone
}
const badges=[...$('chain').children]
badges.forEach((node,i)=>node.prepend(paint(i)))
let game=null,busy=false
function fail(error){
  book.dataset.reason=/^[A-Z_]{1,30}$/.test(error?.message)?error.message:'PLAY'
  show('failure')
}
// Draw one static, non-interactive layer under the controls. All ornaments
// share the same paper palette as the book. No textures or frame callbacks.
function gardenFrame(canvas){
  canvas.width=2400
  canvas.height=1350
  const c=canvas.getContext('2d')
  if(!c)return
  c.scale(1.5,1.5)
  let seed=6297
  const roll=()=>((seed=seed*16807%2147483647)/2147483647)
  const shape=(d,color,edge,width=1)=>{
    const p=new Path2D(d)
    if(color){c.fillStyle=color;c.fill(p)}
    if(edge){c.strokeStyle=edge;c.lineWidth=width;c.stroke(p)}
  }
  const paint=(y1,y2,...stops)=>{
    const g=c.createLinearGradient(0,y1,0,y2)
    stops.forEach((color,i)=>g.addColorStop(i/(stops.length-1),color))
    return g
  }
  const at=(x,y,size,angle,draw)=>{
    c.save()
    c.translate(x,y)
    c.rotate(angle)
    c.scale(size,size)
    draw()
    c.restore()
  }
  const dot=(x,y,r,color)=>{
    c.fillStyle=color
    c.beginPath()
    c.arc(x,y,r,0,Math.PI*2)
    c.fill()
  }
  function leaf(x,y,length,angle,pale){
    at(x,y,length/100,angle,()=>{
      const g=pale?paint(-25,30,'#d3d683','#79a668','#286451'):paint(-30,35,'#78b077','#338065','#194c46')
      shape('M0 0 Q35 -47 100 -7 Q63 48 0 0',g,'#0e3c3d85',1.5)
      shape('M0 0 Q47 8 100 -7 Q56 45 0 0','#053a3f35')
      shape('M0 0 Q46 6 95 -6 M25 1 L45 -13 M42 1 L66 -12 M39 2 L57 13',null,'#ffed9c80',1.6)
    })
  }
  function rose(x,y,r,white=false){
    at(x,y,r/50,roll()*6.28,()=>{
      dot(0,5,46,'#112a3094')
      const [deep,mid,light,edge]=white?['#935449','#eaa769','#ffe0a1','#fffde1']:
        ['#781f3b','#bf354b','#fe736b','#ffb089']
      dot(0,0,44,deep)
      for(let ring=0;ring<3;ring++){
        const petals=6-ring
        const gradient=paint(-52,0,edge,light,mid,deep)
        for(let i=0;i<petals;i++){
          at(0,0,[1,.72,.45][ring],6.283*i/petals+ring*1.5,()=>{
            shape('M-24 -13 C-32 -28 -29 -42 -13 -46 C-4 -50 10 -49 15 -45 C31 -43 35 -23 22 -15 Q-1 -3 -24 -13',gradient,deep+'90',1.4)
            shape('M-25 -26 Q-23 -44 4 -44 Q-17 -39 -25 -26',edge)
          })
        }
      }
      dot(0,0,10,deep)
      shape('M-10 6 Q-16 -7 -3 -11 Q9 -13 11 -1 Q-6 -9 -4 3 Q3 7 6 0 Q1 12 -10 6',mid,edge,1.7)
    })
  }
  function bloom(x,y,scale){
    at(x,y,scale,roll()*3,()=>{
      for(let i=0;i<5;i++){
        c.rotate(1.257)
        shape('M0 1 Q-10 -8 -2 -12 Q8 -12 5 -4 L0 1','#fff4c8','#a77448',.7)
      }
      dot(0,0,4,'#d98439');dot(-1,-1,2,'#ffdc63')
    })
  }
  function spray(x,y,size,angle){
    at(x,y,size,angle,()=>{
      shape('M-8 2 Q108 -55 240 -1 Q268 6 263 -15 Q260 -26 250 -18',null,'#f2ce81',2)
      for(let i=0;i<6;i++){
        const s=1-i*.095
        leaf(i*36,-18+((i-3)**2)*1.9,85*s,-.7+roll()*.36,i%3===0)
        leaf(i*36,-17+((i-3)**2)*1.9,78*s,.5+roll()*.42,i%3===2)
      }
      bloom(201,-7,.85);bloom(185,9,.55)
      dot(225,-9,3.3,'#ffd887')
    })
  }
  const line='M-55 -50 H1655 V281 Q1510 140 1335 128 Q1130 89 988 125 Q878 94 778 107 Q578 147 436 116 Q172 97 -55 288 Z'
  c.save()
  c.shadowColor='#13332c75';c.shadowOffsetY=13;c.shadowBlur=26
  shape(line,paint(0,251,'#102f39','#1e5346','#508354'))
  shape('M-80 938 V661 Q91 837 343 803 Q455 790 574 886 Q829 938 1051 832 Q1212 767 1402 798 Q1510 808 1680 602 V938Z',paint(750,935,'#33694e','#102f39'))
  c.restore()
  for(let i=0;i<2;i++){
    c.save()
    if(i){c.translate(1600,0);c.scale(-1,1)}
    for(let j=0;j<14;j++){
      const x=j*62
      const y=74+Math.cos(x/81)*13+Math.max(0,158-x)*.37
      leaf(x,y,82+roll()*34,-.24+roll()*.85,j%3===1)
      leaf(x+22,y,74+roll()*35,1.88+roll()*.84,j%5===0)
      if(j<9)leaf(x+21,884-Math.cos(j)*12,70+roll()*33,-.66+roll()*.65,j%4===0)
    }
    spray(40,84,1.18,1.44)
    spray(-6,275,.74,1.77)
    spray(90,165,1.12,-.03)
    spray(322,99,.98,-.01)
    spray(612,83,.65,-.09)
    spray(12,822,1.38,-1.39)
    spray(23,613,.67,-1.55)
    spray(43,813,1.18,-.03)
    spray(344,839,.96,-.2)
    spray(456,847,.84,.30)
    rose(496,837,18,true)
    rose(90,165,55)
    rose(165,144,30,true)
    rose(485,103,27,i===0)
    rose(44,281,23,true)
    rose(106,795,48,i===1)
    rose(178,825,36,i===0)
    rose(351,841,26)
    rose(47,655,26)
    for(const [x,y] of [[207,162],[189,188],[396,112],[443,119],[587,83],[55,227],[78,245],[125,728],[112,748],[243,809],[274,837],[304,830],[456,796]]){
      bloom(x,y,.62+roll()*.83)
    }
    for(let j=0;j<39;j++){
      const x=110+roll()*521,y=j%2?146+roll()*90:764-roll()*96
      at(x,y,.38+roll()*.83,.02,()=>j%5?dot(0,0,2,'#fff3bcb0'):
        shape('M0 -12 Q1 -2 7 0 Q1 1 0 12 Q-1 1 -7 0 Q-1 -2 0 -12','#fff8c7'))
    }
    c.restore()
  }
}
gardenFrame($('garland'))
__PORTRAIT__
function fresh(){
  const canvas=document.createElement('canvas')
  canvas.setAttribute('aria-label','点击物件互动，点击地面行走')
  stage.replaceChildren(canvas)
  const tokens=new Set(), events=new AbortController(), api=Object.freeze({})
  const {width,height}=canvas.getBoundingClientRect()
  const w=Math.round(width),h=Math.round(height)
  const state={locked:false,food:false,key:false,drink:false,scale:scales[0],room:rooms[0],
    next:items[0],end:false}
  const ref={current:Object.create(null)}
  let world,methods,monitor,enamel,closing=false,chosen,task,notice,press,kind,latest
  let doorFrame=-1,watch=0,guest,sight
  const call=(i,...args)=>Reflect.apply(methods[i],world,args)
  function step(){
    return state.end?5:state.room===rooms[1]?4:state.drink?3:state.key?2:state.food?1:0
  }
  function update(){
    const at=step()
    book.dataset.step=String(at)
    $('room').textContent=at<4?'方格小屋':'蔷薇花园'
    $('size').textContent=state.drink?'小小的':state.food?'高高的':'原来的身高'
    badges.forEach((b,i)=>{
      b.dataset.on=String(i<at)
      b.setAttribute('aria-label',['蛋糕','钥匙','药水'][i]+(i<at?'，已获得':'，未获得'))
    })
  }
  function help(){
    message(['点一点屋里的物件，想办法打开那扇小门。',
      '长高了！试试桌上的东西。','门有点小。找找让身体变小的东西。',
      '带上小钥匙，点开那扇门。','看看花园里谁在等你。','走到朋友身边……'][step()])
  }
  function safe(fn){
    return (...args)=>{
      if(closing||book.dataset.page==='failure')return
      try{return fn(...args)}catch(e){fail(e)}
    }
  }
  function later(fn,ms){
    const token=setTimeout(safe(()=>{tokens.delete(token);fn()}),ms)
    tokens.add(token)
    return token
  }
  function feedback(tone){
    return (text,ms=3000)=>{
      must(typeof text==='string'&&text.length&&Number.isFinite(ms)&&ms>0)
      if(tone==='no')signal('rejected')
      message(text,tone)
      clearTimeout(notice)
      tokens.delete(notice)
      // A long walk must not use up the time available to read a refusal.
      // The next object action replaces it, even on a slow renderer.
      if(tone!=='no')notice=later(help,ms)
    }
  }
  const set=k=>value=>{state[k]=value}
  function releaseFlash(id){
    must(id===chosen&&task&&!task.cleared)
    call(13,id)
    task.cleared=true
    signal('restores')
  }
  function move(x,z){
    must(Number.isFinite(x)&&Number.isFinite(z),'POSITION')
    call(2,x,z)
    task={x,z,cleared:false,landed:0,opening:false}
    signal('moves')
  }
  function delegate(i,fn){ref.current[keys[i]]=fn}
  delegate(2,move)
  for(const i of [3,4,5,12])delegate(i,(...args)=>call(i,...args))
  delegate(13,safe(releaseFlash))
  delegate(6,()=>{
    call(6)
    task.opening=true
    signal('opened')
    message('门开了……')
  })
  delegate(7,()=>{
    must(task?.opening&&task.cleared&&state.room===rooms[0],'DOOR')
    call(7)
    must(call(9)===rooms[1],'SWITCH')
    doorFrame=monitor.current()[0]
    signal('entered')
  })
  function finish(value){
    must(!state.end&&state.room===rooms[1]&&state.food&&state.drink&&state.key&&
      typeof value==='string'&&value.length>0&&task,'FINISH')
    state.end=true
    $('guide').hidden=true
    message('走到朋友身边……')
    signal('ended')
  }
  // Place the guide above the model's actual screen projection. It has no
  // hit area. Projection and picking still use the same original camera.
  function pointOutGuest(){
    if(!guest)return
    const box=new THREE.Box3().setFromObject(guest)
    if(box.isEmpty())return
    const c=box.getCenter(new THREE.Vector3())
    c.y=box.max.y
    c.project(monitor.current()[2])
    if(![c.x,c.y,c.z].every(n=>Number.isFinite(n)&&Math.abs(n)<1))return
    const guide=$('guide')
    guide.style.left=(50+50*c.x)+'%'
    guide.style.top=(50-50*c.y)+'%'
    guide.hidden=false
  }
  // The garden starts in the original wide shot. Only once both characters
  // have really been drawn do we choose a sub-frustum. The original camera
  // then owns both the projection and its inverse for all subsequent picks.
  let focus=null
  function compose(camera,n){
    if(!camera?.isPerspectiveCamera||camera.view!=null||camera.filmOffset!==0)return
    const actor=monitor.actor()
    if(!guest||!actor)return
    const boxes=[guest,actor].map(model=>new THREE.Box3().setFromObject(model))
    if(boxes.some(box=>box.isEmpty()))return
    const p=boxes[0].getCenter(new THREE.Vector3()).project(camera)
    const ax=.5+.5*p.x,ay=.5-.5*p.y
    if(!(ax>.12&&ax<.88&&ay>.18&&ay<.82))return
    // Reserve space for walking past the friend on either side. Also allow
    // for the top controls, bottom dialogue and the non-interactive pointer.
    let zoom=Math.min(2.4,.5+4.2*Math.min(ax,1-ax))
    const point=new THREE.Vector3()
    const bound=(a,b,lo,hi)=>b<a?(a-lo)/(a-b):b>a?(hi-a)/(b-a):Infinity
    for(const box of boxes)for(let i=0;i<8;i++){
      point.set(i&1?box.max.x:box.min.x,i&2?box.max.y:box.min.y,i&4?box.max.z:box.min.z)
      point.project(camera)
      if(!(Math.abs(point.z)<1))return
      zoom=Math.min(zoom,bound(ax,.5+.5*point.x,.06,.94),bound(ay,.5-.5*point.y,.16,.84))
    }
    if(!(zoom>1.04))return
    focus={camera,n,ax,ay,zoom,aspect:camera.aspect,initial:camera.view,
      duration:matchMedia('(prefers-reduced-motion: reduce)').matches?0:12}
  }
  function closeUp(n){
    if(!focus)return true
    const {camera,aspect,ax,ay,zoom,duration}=focus
    const age=n-focus.n
    must(monitor.current()[2]===camera&&camera.aspect===aspect,'LENS')
    if(focus.full!==undefined)return n>focus.full
    const t=duration?Math.min(age/duration,1):1
    const span=1/(1+(zoom-1)*t*t*(3-2*t))
    camera.setViewOffset(aspect,1,aspect*ax*(1-span),ay*(1-span),aspect*span,span)
    if(t===1)focus.full=n
    return false
  }
  // Keep the walking projection through the last real step. Use one bounded
  // view of both actors for the portrait, to the right of the closing page.
  let portrait=null
  class PortraitRenderer extends THREE.WebGLRenderer {
    constructor(options){
      super(options)
      const render=this.render
      this.render=(scene,camera,...args)=>{
        const frame=portrait
        if(!frame||closing||frame.drawing||camera!==frame.camera||this.getRenderTarget()!==null)
          return render.call(this,scene,camera,...args)
        frame.drawing=true
        const draw=()=>render.call(this,scene,camera,...args)
        try{
          return frame.pose(frame.mix,()=>frame.shade?frame.shade.paint(scene,frame.mix,draw):draw())
        }
        finally{frame.drawing=false}
      }
    }
  }
  function framing(camera){
    const bounds=new THREE.Box2(),p=new THREE.Vector3(),q=new THREE.Vector2()
    for(const model of [monitor.actor(),guest]){
      const box=new THREE.Box3().setFromObject(model)
      if(box.isEmpty())return null
      for(let i=0;i<8;i++){
        p.set(i&1?box.max.x:box.min.x,i&2?box.max.y:box.min.y,i&4?box.max.z:box.min.z)
        p.project(camera)
        if(![p.x,p.y,p.z].every(x=>Number.isFinite(x)&&Math.abs(x)<1))return null
        bounds.expandByPoint(q.set(.5+.5*p.x,.5-.5*p.y))
      }
    }
    return bounds
  }
  function gather(n){
    if(!focus)return true
    const {camera,aspect,duration}=focus
    must(camera===monitor.current()[2]&&camera.aspect===aspect,'LENS')
    if(!portrait){
      must(monitor.visitor.result()?.unbound===1,'ARRIVAL')
      const pose=portraitPose(THREE,monitor.actor(),guest,camera)
      if(!pose)return true
      const bounds=pose(1,()=>framing(camera))
      if(!bounds)return true
      const q=new THREE.Vector2(),size=bounds.getSize(q)
      const zoom=Math.min(3.5,.395/size.x,.56/size.y)
      if(!(zoom>1))return true
      const center=bounds.getCenter(q)
      const v=camera.view,span=v.height/zoom
      const x=v.offsetX+v.width*center.x-aspect*span*.675
      const y=v.offsetY+v.height*center.y-span*.484
      const shade=portraitShadows(THREE,monitor.actor(),guest,camera)
      portrait={start:n,view:{...v},span,x,y,camera,pose,shade,mix:0}
      sight?.portrait()
      book.dataset.portrait='yes'
    }
    if(portrait.full!==undefined)return n>portrait.full
    const t=duration?Math.min(1,(n-portrait.start)/14):1
    portrait.mix=t*t*(3-2*t)
    const mix=(a,b)=>a+(b-a)*portrait.mix
    const {view,span,x,y}=portrait
    const height=mix(view.height,span)
    camera.setViewOffset(aspect,1,mix(view.offsetX,x),mix(view.offsetY,y),aspect*height,height)
    if(t===1)portrait.full=n
    return false
  }
  function releaseView(){
    portrait?.shade?.dispose()
    portrait=null
    delete book.dataset.portrait
    if(!focus)return
    const {camera,initial,aspect}=focus
    camera.view=initial
    camera.aspect=aspect
    camera.updateProjectionMatrix()
    focus=null
  }
  function track(){
    if(!task)return
    const n=monitor.current()[0]
    update()
    if(task.opening){
      if(doorFrame<0||n<doorFrame+42)return
      if(!focus){
        const s=monitor.sample()
        must(!s.error&&s.drawnMask===3&&s.modelsDrawn===2&&monitor.hedge()?.hedgeDrawn===1,'GARDEN')
        compose(monitor.current()[2],n)
      }
      if(!closeUp(n))return
      const settled=monitor.sample()
      must(!settled.error&&settled.drawnMask===3&&settled.modelsDrawn===2,'FRAMING')
      pointOutGuest()
    }else{
      const p=call(8)
      if(p.x!==task.x||p.z!==task.z)return
      if(!task.landed)task.landed=n
      if(!task.cleared||n<task.landed+(state.end?8:3))return
      if(state.end&&!gather(n))return
      signal('arrivals')
    }
    task=null
    book.dataset.motion='idle'
    if(state.end){
      must(monitor.visitor.result()?.unbound===1&&monitor.sample().drawnMask===3,'FINISH')
      show('result')
      signal('results')
    }
  }
  const tick=safe(()=>{
    if(state.room===rooms[1]&&guest){
      sight??=sightline(THREE,monitor.actor(),guest)
      sight.update(monitor.current()[2])
    }
    if(task)track()
    if(!state.end||task)watch=requestAnimationFrame(tick)
  })
  function hit(e){
    const {left,top,width,height}=canvas.getBoundingClientRect()
    const u=(e.clientX-left)/width,v=(e.clientY-top)/height
    if(u<0||v<0||u>=1||v>=1)return
    signal('trusted')
    const original=()=>call(1,left+width*(1-v),top+height*u,{left,top,width,height})
    let result
    if(state.room===rooms[1]){
      try{
        result=monitor.visitor.pick(items[4],u,v,monitor.current()[2],original)
        const proof=monitor.visitor.result()
        must(proof?.unbound===1&&proof.meshHit===1&&proof.bound===1,'RESTORE')
        signal('meshHit')
        signal('cleared')
      }catch(err){
        if(err.message!=='MESH_MISS')throw err
        result=original()
      }
    }else result=original()
    if(!result)return
    const [type,...args]=Object.values(result)
    if(args.length===2&&args.every(Number.isFinite)){
      if(!state.end){
        move(...args)
        task.cleared=true
        book.dataset.motion='walk'
      }
      return
    }
    if(args.length!==1||!items.includes(args[0]))return
    must(typeof type==='string'&&type&&(!kind||type===kind),'KIND')
    kind=type
    chosen=args[0]
    must(state.room===call(9)&&((chosen===items[4])===(state.room===rooms[1])),'PLACE')
    signal('picks')
    clearTimeout(notice)
    tokens.delete(notice)
    const fn=actions.bind(ref,state.locked,set('locked'),state.food,set('food'),
      state.key,set('key'),state.drink,set('drink'),state.scale,set('scale'),state.room,
      set('room'),set('next'),finish,feedback('no'),feedback('yes'),feedback('note'),later)
    fn(chosen)
    must(task&&!state.locked,'APPLY')
    update()
    book.dataset.motion='walk'
  }
  function listen(){
    const on=(node,name,fn)=>node.addEventListener(name,safe(fn),{signal:events.signal})
    const primary=e=>e.isPrimary&&e.isTrusted&&e.button===0&&e.pointerType==='mouse'
    on(canvas,'pointerdown',e=>{
      if(!primary(e)||state.end||task?.opening||task&&!task.cleared||book.dataset.page!=='play')return
      press=[e.pointerId,e.clientX,e.clientY]
      canvas.setPointerCapture(e.pointerId)
    })
    on(canvas,'pointerup',e=>{
      const start=press
      press=null
      if(!start||!primary(e)||e.pointerId!==start[0]||book.dataset.page!=='play'||
        Math.hypot(e.clientX-start[1],e.clientY-start[2])>9)return
      hit(e)
    })
    const cancel=()=>{press=null}
    for(const name of ['pointercancel','lostpointercapture'])on(canvas,name,cancel)
    on(window,'blur',cancel)
    on(window,'keydown',e=>{if(e.key==='Escape')cancel()})
    on(canvas,'webglcontextlost',()=>{throw Error('LOST')})
  }
  async function boot(){
    const decoder=window.MeshoptDecoder
    must(w>1&&h>1&&decoder?.supported===true&&decoder.ready instanceof Promise,'DECODER')
    let ready=false
    function open(c,opts){
      must(c===canvas&&!monitor&&Object.values(opts).includes(api),'SCOPE')
      monitor=instrument({...THREE,WebGLRenderer:PortraitRenderer},GLTFLoader,surface,c,1,paths.slice(12),paths.slice(0,12))
      const remember=monitor.visitor.remember
      monitor.visitor.remember=node=>{remember(node);guest=node}
      return monitor.scope
    }
    const [factory]=make(open,async()=>{await decoder.ready;ready=true;return true},
      ()=>{must(ready,'DECODER');return decoder})
    world=factory(api,{height:h,left:0,node:canvas,top:0,width:w})
    methods=Object.values(world)
    must(methods.length===15&&keys.every((k,i)=>Object.keys(world)[i]===k)&&methods[0]===monitor.scope,'SLOTS')
    const deadline=performance.now()+70000
    let loaded=false
    do{
      await pause(70)
      if(closing)return
      const s=monitor.sample()
      must(!s.error&&!s.contextLost&&!s.rendererDisposed,'DRAW')
      if(ready&&s.modelLoaded===2&&s.textureLoaded&&s.textureLoaded===s.textureLoads&&s.drawnMask===1){
        if(latest===undefined)latest=s.renders
        if(s.renders>=latest+2&&s.sampledAt>latest){loaded=true;break}
      }else latest=undefined
    }while(performance.now()<deadline)
    must(loaded&&monitor.current()[0]>=latest+2&&call(9)===rooms[0],'LOAD')
    const ids=items.slice(0,3)
    enamel=decorate(THREE,monitor,ids,paint)
    must(await enamel.start()===true,'ENAMEL')
    if(closing)return
    const spheres=[...monitor.current()[1]]
    monitor.visitor.learn(ids.map(id=>{
      const found=spheres.filter(o=>Object.values(o.userData).includes(id))
      must(found.length===1,'TAG')
      return found[0]
    }),ids,items[4])
    $('guide').hidden=true
    update()
    help()
    listen()
    book.dataset.motion='idle'
    signal('boots')
    tick()
  }
  async function close(){
    closing=true
    events.abort()
    press=null
    cancelAnimationFrame(watch)
    for(const token of tokens)clearTimeout(token)
    tokens.clear()
    ref.current=null
    let ok=false
    try{
      releaseView()
      sight?.release()
      enamel?.release()
      if(methods){call(14);ok=true}
    }finally{
      const s=await monitor?.close()
      canvas.remove()
      if(ok){
        must(s.scopeDisposed&&s.rendererDisposed&&s.contextLost&&!s.error,'CLEANUP')
        signal('released')
      }
    }
  }
  return {boot,close}
}
async function turn(next){
  if(busy)return
  busy=true
  try{
    const last=game
    game=null
    show('loading')
    if(last)await last.close()
    if(next==='cover'){show('cover');return}
    game=fresh()
    await game.boot()
    await frame()
    show('play')
    if(last)signal('restarted')
  }catch(error){fail(error)}
  finally{busy=false}
}
for(const id of ['start','again','reset'])$(id).addEventListener('click',()=>turn('play'))
for(const id of ['back','home','exit'])$(id).addEventListener('click',()=>turn('cover'))
window.addEventListener('pagehide',()=>{game?.close().catch(()=>{});game=null},{once:true})
show('cover')
