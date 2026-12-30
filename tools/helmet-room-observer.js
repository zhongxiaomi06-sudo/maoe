(function(THREE,GLTFLoader,platform,canvas,ratio,models,textures){
  'use strict'
  const counts={
    modelLoads:0,modelUnique:0,modelLoaded:0,modelErrors:0,
    textureLoads:0,textureUnique:0,textureLoaded:0,textureErrors:0,
    renders:0,triangles:0,pixels:0,colors:0,sampledAt:0,
    modelsInScene:0,modelsDrawn:0,loadedMask:0,drawnMask:0,
    alphaLoads:0,alphaMaterials:0,alphaDraws:0,
    rendererDisposed:false,scopeDisposed:false,contextLost:false,error:''
  }
  function fault(code){counts.error||='ROOM_OBSERVER_'+code}
  function refuse(code){fault(code);throw Error('ROOM_OBSERVER_'+code)}
  const roots=new WeakMap()
  let requested=true,gl=null,buffer=null,previous=0
  const bits=mask=>(mask&1)+(mask>>1&1)

  // Track only successful loads of the pinned second texture. A duplicate
  // request, or a second WebP with alpha, is not a material identity.
  const layers=new WeakSet()
  let panel=null,paint=null
  function preparePanel(scene){
    if(!counts.alphaLoads)return
    let found=null
    scene.traverse(mesh=>{
      const m=mesh.material
      if(Array.isArray(m)){
        if(m.some(part=>layers.has(part?.map)))refuse('ALPHA')
        return
      }
      if(!layers.has(m?.map))return
      if(found||!(mesh instanceof THREE.Mesh)||!(mesh.geometry instanceof THREE.BoxGeometry)||
        !(m instanceof THREE.MeshStandardMaterial)||m.opacity!==1||m.alphaMap||m.alphaTest!==0||
        !m.depthTest||m.blending!==THREE.NormalBlending)refuse('ALPHA')
      found=mesh
    })
    if(panel){
      if(found!==panel||panel.material!==paint||!paint.transparent||paint.depthWrite)refuse('ALPHA')
    }else if(found){
      const material=found.material
      if(material.transparent||!material.depthWrite)refuse('ALPHA')
      // Change the draw queue before it is sorted. Retain depth testing
      // against opaque geometry without writing depth through the holes.
      material.transparent=true
      material.depthWrite=false
      material.needsUpdate=true
      panel=found
      paint=material
      counts.alphaMaterials++
    }
  }

  function observeLoader(Base,kind,paths,pattern,size){
    if(!Array.isArray(paths)||paths.length!==size)refuse('PATHS')
    const allowed=[...paths],seen=new Set()
    if(new Set(allowed).size!==size||!allowed.every(v=>typeof v==='string'&&pattern.test(v)))
      refuse('PATHS')
    return class extends Base {
      load(url,onLoad,onProgress,onError){
        counts[kind+'Loads']++
        const index=allowed.indexOf(url)
        let settled=false
        function fail(code){
          if(!settled)counts[kind+'Errors']++
          settled=true
          fault(code)
        }
        if(index<0||this.path||this.resourcePath||counts.scopeDisposed){
          fail('ADDRESS')
          refuse('ADDRESS')
        }
        seen.add(url)
        counts[kind+'Unique']=seen.size
        function success(value){
          if(settled)refuse('CALLBACK')
          if(kind==='model'){
            if(!value?.scene?.isObject3D){
              fail('ROOT')
              refuse('ROOT')
            }
            roots.set(value.scene,1<<index)
            counts.loadedMask|=1<<index
          }else if(index===1){
            if(!(value instanceof THREE.Texture))refuse('ALPHA')
            layers.add(value)
            counts.alphaLoads++
          }
          settled=true
          counts[kind+'Loaded']++
          requested=true
          if(onLoad)return Reflect.apply(onLoad,this,arguments)
        }
        function failure(){
          fail(kind==='model'?'MODEL':'TEXTURE')
          if(onError)return Reflect.apply(onError,this,arguments)
        }
        try{return super.load(url,success,onProgress,failure)}
        catch(e){if(!settled)fail('LOAD');throw e}
      }
    }
  }
  const Model=observeLoader(GLTFLoader,'model',models,/^\.\/r\/[a-f0-9]{64}\.glb$/,2)
  const TextureLoader=observeLoader(THREE.TextureLoader,'texture',textures,
    /^\.\/r\/[a-f0-9]{64}\.(?:webp|png)$/,12)

  // Read immediately after a requested draw. A browser can discard its default
  // framebuffer on presentation. Keep at most one strip, including row padding.
  function measure(){
    const w=gl.drawingBufferWidth,h=gl.drawingBufferHeight
    if(!w||!h||gl.getParameter(gl.READ_FRAMEBUFFER_BINDING)||
      gl.getParameter(gl.PIXEL_PACK_BUFFER_BINDING)||gl.getParameter(gl.PACK_ROW_LENGTH)||
      gl.getParameter(gl.PACK_SKIP_ROWS)||gl.getParameter(gl.PACK_SKIP_PIXELS))refuse('BUFFER')
    const align=gl.getParameter(gl.PACK_ALIGNMENT)
    const stride=Math.ceil(w*4/align)*align
    const rows=Math.min(h,Math.max(1,Math.floor(8388608/stride)))
    if(!buffer||buffer.length<stride*rows)buffer=new Uint8Array(stride*rows)
    const rgb=(r,g,b)=>(r<<16)|(g<<8)|b
    const clear=rgb(...Array.from(gl.getParameter(gl.COLOR_CLEAR_VALUE),v=>Math.round(v*255)))
    const dx=Math.ceil(w/64),dy=Math.ceil(h/64),colors=new Set()
    let pixels=0
    for(let y=0;y<h;y+=rows){
      const n=Math.min(rows,h-y)
      gl.readPixels(0,y,w,n,gl.RGBA,gl.UNSIGNED_BYTE,buffer)
      if(gl.isContextLost()||gl.getError()!==gl.NO_ERROR)refuse('READ')
      for(let row=0;row<n;row++){
        const grid=(y+row)%dy===Math.floor(dy/2)
        for(let x=0,p=row*stride;x<w;x++,p+=4){
          if(!buffer[p+3])continue
          const color=rgb(buffer[p],buffer[p+1],buffer[p+2])
          if(color)pixels++
          if(grid&&x%dx===Math.floor(dx/2)&&color!==clear)colors.add(color)
        }
      }
    }
    counts.pixels=pixels
    counts.colors=colors.size
    counts.sampledAt=counts.renders
    requested=false
  }

  class WebGLRenderer extends THREE.WebGLRenderer {
    constructor(options){
      super(options)
      const dispose=this.dispose,render=this.render,draw=this.renderBufferDirect
      gl=this.getContext()
      let frame=null
      this.dispose=()=>{
        const result=dispose.call(this)
        counts.rendererDisposed=true
        return result
      }
      // r180 calls renderBufferDirect for shadows and transmission too. Count
      // only actual triangles for the caller's camera in the canvas pass.
      this.renderBufferDirect=(...args)=>{
        const [camera,scene,,,object]=args
        const pass=frame&&frame.camera===camera&&frame.scene===scene&&this.getRenderTarget()===null
        const before=this.info.render.triangles
        const result=draw.apply(this,args)
        if(pass){
          const delta=this.info.render.triangles-before
          if(delta>=1){
            frame.triangles+=Math.floor(delta)
            if(object===panel&&panel&&args[3]===paint)frame.panel=true
            for(let o=object;o&&o!==scene;o=o.parent)frame.drawn|=roots.get(o)||0
          }
        }
        return result
      }
      this.render=(...args)=>{
        const [scene,camera]=args,outer=frame
        const before=this.info.render.frame
        frame={scene,camera,drawn:0,triangles:0}
        try{
          if(!outer&&this.getRenderTarget()===null)preparePanel(scene)
          const result=render.apply(this,args)
          if(outer||this.getRenderTarget()!==null||this.info.render.frame===before)return result
          if(gl.isContextLost()){fault('CONTEXT');return result}
          let present=0
          scene.traverse(o=>{present|=roots.get(o)||0})
          const changed=present!==previous||counts.drawnMask!==frame.drawn
          previous=present
          counts.renders++
          if(frame.panel)counts.alphaDraws++
          counts.triangles=frame.triangles
          counts.modelsInScene=bits(present)
          counts.drawnMask=frame.drawn
          counts.modelsDrawn=bits(frame.drawn)
          if(requested||changed){
            try{measure()}catch{fault('READ')}
          }
          return result
        }catch(e){fault('RENDER');throw e}
        finally{frame=outer}
      }
    }
  }

  const base=platform({...THREE,WebGLRenderer,TextureLoader},Model,canvas,ratio)
  function dispose(){
    if(counts.scopeDisposed)return
    try{base.dispose();counts.scopeDisposed=true}
    catch(e){fault('DISPOSE');throw e}
  }
  const scope=Object.freeze({...base,dispose})
  let notify
  function lost(event){
    if(event.isTrusted&&event.target===canvas&&gl?.isContextLost()){
      counts.contextLost=true
      if(notify)notify()
    }
  }
  canvas.addEventListener('webglcontextlost',lost)
  function sample(){
    requested=true
    return {...counts}
  }
  let closing
  async function finish(){
    try{dispose()}catch{fault('DISPOSE')}
    if(gl&&!counts.contextLost){
      await new Promise(resolve=>{
        const timer=setTimeout(resolve,2500)
        notify=()=>{clearTimeout(timer);resolve()}
      })
    }
    canvas.removeEventListener('webglcontextlost',lost)
    notify=null
    buffer=null
    panel=paint=null
    return sample()
  }
  return {scope,sample,close:()=>closing??=finish()}
})
