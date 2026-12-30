// The scene is drawn on an attached WebGL canvas. All visual rules (including
// the height palette) are identical on both sides of the trusted input.
(async (T,source,eye,radius,getContext) => {
  const W=1366,H=768,ratio=W/H,half=radius*3
  const root=document.body
  ensure(root&&root.isConnected&&!root.children.length&&innerWidth===W&&innerHeight===H&&
    devicePixelRatio===1&&document.visibilityState==='visible','STRIKE_VIEW')
  const canvas=document.createElement('canvas')
  canvas.style.position='fixed'
  canvas.style.left='0px'
  canvas.style.top='0px'
  root.appendChild(canvas)
  const gl=apply(getContext,canvas,['webgl2',{alpha:false,antialias:false,preserveDrawingBuffer:true}])
  ensure(gl instanceof WebGL2RenderingContext&&gl.canvas===canvas&&!gl.isContextLost(),'STRIKE_GL')
  const loss=gl.getExtension('WEBGL_lose_context')
  ensure(loss,'STRIKE_GL')
  const renderer=new T.WebGPURenderer({canvas,context:gl,forceWebGL:true,antialias:false})
  ensure(radius>0&&finite(radius),'STRIKE_AIM')
  const camera=new T.OrthographicCamera(-ratio*half,ratio*half,half,-half,0,100*radius)
  camera.position.copy(eye)
  camera.up.set(0,0,-1)
  camera.lookAt(eye.x,eye.y-1,eye.z)
  camera.updateProjectionMatrix()
  camera.updateMatrixWorld(true)
  const pointer=new T.Raycaster(),ndc={x:0,y:0}
  const rect=()=>{
    const b=canvas.getBoundingClientRect()
    ensure(canvas.isConnected&&canvas.parentNode===root&&b.left===0&&b.top===0&&
      b.width===W&&b.height===H&&document.elementFromPoint(W/2,H/2)===canvas&&
      getComputedStyle(canvas).opacity==='1'&&!document.hidden,'STRIKE_VIEW')
    return b
  }
  function hit(x,y){
    const b=rect()
    ndc.x=(x-b.left)*2/b.width-1
    ndc.y=1-(y-b.top)*2/b.height
    pointer.setFromCamera(ndc,camera)
    const {origin,direction}=pointer.ray
    ensure(origin.distanceTo(eye)<1e-6&&Math.abs(direction.y+1)<1e-10&&
      Math.abs(direction.x)+Math.abs(direction.z)<1e-10,'STRIKE_AIM')
    const hits=[]
    hits.push=h=>{
      if(!hits.length||h.distance<hits[0].distance)hits[0]=h
      return hits.length
    }
    for(const obj of source.children){
      if(obj instanceof T.Mesh&&obj.visible&&obj.material?.visible)pointer.intersectObject(obj,false,hits)
    }
    ensure(hits.length===1&&hits[0].object.geometry===contactHit.geometry&&
      Math.abs(hits[0].distance-contactHit.distance)<1e-6&&
      hits[0].distance>0&&hits[0].distance<camera.far,'STRIKE_AIM')
  }
  const clicks=[],ctrl=new AbortController()
  let allow,stage=0,baseline
  const input=new Promise(done=>{allow=done})
  const frames=[]
  const draw=async ()=>{
    const scene=new T.Scene(),owned=[]
    let center=false,submitted=0
    const normal=new T.Vector3(),position=new T.Vector3()
    const sun=new T.Vector3(-.62,.74,.36).normalize()
    try{
      for(const s of source.children){
        if(!(s instanceof T.Mesh)||!s.visible||!s.material?.visible)continue
        const {geometry:g,matrixWorld:m}=s
        const a=g.attributes,idx=g.index
        const transform=new T.Matrix3().getNormalMatrix(m)
        const colors=new Float32Array(a.position.count*3),used=new Uint8Array(a.position.count)
        for(let j=0;j<idx.count;j++){
          const i=idx.array[j]
          ensure(i<used.length,'STRIKE_VERTEX')
          if(used[i])continue
          used[i]=1
          position.fromBufferAttribute(a.position,i).applyMatrix4(m)
          normal.fromBufferAttribute(a.normal,i).applyMatrix3(transform).normalize()
          const key=(normal.dot(sun)*.5+.5)**2
          const height=.5+.5*Math.tanh((position.y-eye.y+radius)/radius)
          ensure(finite(height)&&finite(key)&&Math.abs(normal.lengthSq()-1)<1e-6,'STRIKE_VERTEX')
          colors.set([.035+.76*key*height,.072+.56*height+.18*key,.115+.195*key+.148*height],i*3)
        }
        const geometry=new T.BufferGeometry(),material=new T.MeshBasicNodeMaterial()
        owned.push(geometry,material)
        geometry.setIndex(idx)
        geometry.setAttribute('position',a.position)
        geometry.setAttribute('normal',a.normal)
        geometry.setAttribute('color',new T.BufferAttribute(colors,3))
        geometry.setDrawRange(g.drawRange.start,g.drawRange.count)
        geometry.boundingSphere=g.boundingSphere.clone()
        material.vertexColors=true
        material.side=s.material.side
        const mesh=new T.Mesh(geometry,material)
        mesh.matrixAutoUpdate=false
        mesh.matrix.copy(m)
        mesh.renderOrder=s.renderOrder
        let count=-1
        mesh.onBeforeRender=r=>{count=r.info.render.triangles}
        mesh.onAfterRender=r=>{
          const n=r.info.render.triangles-count
          ensure(r===renderer&&count>=0&&int(n)&&n>=0&&n<=idx.count/3,'STRIKE_DRAW')
          if(n>0){
            if(g===contactHit.geometry)center=true
            submitted+=n
          }
        }
        scene.add(mesh)
      }
      renderer.render(scene,camera)
      ensure(center&&submitted>0&&!gl.isContextLost()&&gl.getError()===gl.NO_ERROR,'STRIKE_DRAW')
      hit(W/2,H/2)
      const pixels=new Uint8Array(32*32*4)
      gl.readPixels(W/2-16,H/2-16,32,32,gl.RGBA,gl.UNSIGNED_BYTE,pixels)
      ensure(gl.getError()===gl.NO_ERROR,'STRIKE_GL')
      let changed=0
      for(let i=0;i<pixels.length;i+=4){
        ensure(pixels[i+3]===255,'STRIKE_GL')
        if(baseline&&[0,1,2].some(j=>Math.abs(pixels[i+j]-baseline[i+j])>=3))changed++
      }
      if(baseline)ensure(changed>=16,'STRIKE_PIXELS')
      else baseline=pixels
      frames.push({triangles:submitted,changed})
    }finally{for(const item of owned)item.dispose()}
  }
  async function start(){
    await renderer.init()
    renderer.setSize(W,H,false)
    renderer.setClearColor(0x112239,1)
    await draw()
    const events=['pointerdown','pointerup','click']
    const accept=e=>{
      const n=clicks.length
      ensure(stage===1&&e.type===events[n]&&e.isTrusted&&e.target===canvas&&
        e.button===0&&e.buttons===(n===0?1:0)&&!e.ctrlKey&&!e.altKey&&!e.shiftKey&&!e.metaKey&&
        e.clientX===W/2&&e.clientY===H/2&&
        (n===2||(e.isPrimary&&e.pointerType==='mouse'&&(n===0||clicks[0]===e.pointerId))),'STRIKE_EVENT')
      clicks.push(e.pointerId)
      if(n===2){
        hit(e.clientX,e.clientY)
        stage=2
        allow()
      }
    }
    for(const name of events)canvas.addEventListener(name,e=>{
      try{accept(e)}catch{report(fault||'STRIKE_EVENT')}
    },{signal:ctrl.signal})
    stage=1
    await input
    ensure(stage===2&&clicks.length===3,'STRIKE_EVENT')
  }
  async function end(){
    await draw()
    ensure(stage===2&&clicks.length===3,'STRIKE_EVENT')
    stage=3
    return {clicks:1,trusted:true,center:true,frames}
  }
  return {start,end,step:()=>stage,close:()=>{
    ctrl.abort()
    renderer.dispose()
    loss.loseContext()
    canvas.remove()
  }}
})
