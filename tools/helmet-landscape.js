(async function(T,group,getContext){
  'use strict'
  let stage='API',failure,renderer,gl,loss
  const frames=[]
  const check=ok=>{if(!ok)throw Error()}
  const finite=Number.isFinite,int=Number.isSafeInteger
  try{
    check(Object.isFrozen(T)&&T.REVISION==='187'&&typeof getContext==='function'&&
      [T.WebGPURenderer,T.OrthographicCamera,T.Scene,T.Mesh,T.Group,T.Box3,
        T.Vector3,T.BufferGeometry,T.BufferAttribute].every(v=>typeof v==='function'))
    const scene=new T.Scene(),bounds=new T.Box3()
    const originals=[]
    let pass
    stage='MESH'
    check(group instanceof T.Group&&group.visible&&Array.isArray(group.children))
    for(const original of group.children){
      if(!(original instanceof T.Mesh)||!original.visible||!original.material?.visible)continue
      const {geometry,material,matrixWorld}=original
      check(original.parent===group&&geometry instanceof T.BufferGeometry&&
        geometry.index instanceof T.BufferAttribute&&material.isMaterial===true&&!material.wireframe)
      stage='BOUNDS'
      check(geometry.boundingBox instanceof T.Box3&&!geometry.boundingBox.isEmpty()&&
        matrixWorld.elements.every(finite))
      bounds.union(geometry.boundingBox.clone().applyMatrix4(matrixWorld))

      // Never reparent the inspected objects or copy their transferred buffers.
      stage='MESH'
      const mesh=new T.Mesh(geometry,material)
      mesh.matrixAutoUpdate=false
      mesh.matrix.copy(matrixWorld)
      mesh.renderOrder=original.renderOrder
      originals.push({original,mesh})
      let before=null
      mesh.onBeforeRender=r=>{
        check(pass&&r===renderer&&before===null)
        before=r.info.render.triangles
        check(int(before)&&before>=0)
      }
      mesh.onAfterRender=r=>{
        check(pass&&r===renderer&&before!==null)
        const count=r.info.render.triangles-before
        before=null
        check(int(count)&&count>=0&&count<=geometry.index.count/3)
        if(count){
          pass.drawn.add(mesh)
          pass.triangles+=count
        }
      }
      scene.add(mesh)
    }
    check(originals.length>0)

    // Fit the complete world bounds from above, leaving all corners clear.
    stage='BOUNDS'
    const center=bounds.getCenter(new T.Vector3())
    const span=bounds.getSize(new T.Vector3()).length()
    check(!bounds.isEmpty()&&finite(span)&&span>0&&center.toArray().every(finite))
    const camera=new T.OrthographicCamera(-1,1,1,-1,span/4,span*4)
    camera.position.set(.44,1,.62).normalize().multiplyScalar(span*2).add(center)
    camera.lookAt(center)
    camera.updateMatrixWorld(true)
    const size=bounds.clone().applyMatrix4(camera.matrixWorldInverse).getSize(new T.Vector3())
    check(size.toArray().every(finite)&&size.x>0&&size.y>0)

    stage='GL'
    const canvas=document.createElement('canvas')
    gl=Reflect.apply(getContext,canvas,['webgl2',{
      alpha:false,antialias:false,preserveDrawingBuffer:false
    }])
    check(gl instanceof WebGL2RenderingContext&&gl.canvas===canvas&&!gl.isContextLost())
    loss=gl.getExtension('WEBGL_lose_context')
    check(loss)
    stage='RENDER'
    renderer=new T.WebGPURenderer({canvas,context:gl,forceWebGL:true,antialias:false})
    await renderer.init()
    check(renderer.domElement===canvas)
    renderer.setClearColor(0x081e30,1)
    for(const [width,height] of [[1366,768],[1920,1080]]){
      stage='RENDER'
      const ratio=width/height,half=.55*Math.max(size.x/ratio,size.y)
      camera.left=-ratio*half
      camera.right=ratio*half
      camera.top=half
      camera.bottom=-half
      camera.updateProjectionMatrix()
      renderer.setSize(width,height,false)
      pass={drawn:new Set(),triangles:0}
      renderer.render(scene,camera)
      const meshes=pass.drawn.size,triangles=pass.triangles
      pass=null

      // Sample the default framebuffer in the render turn, before presentation.
      stage='GL'
      check(!gl.isContextLost()&&gl.drawingBufferWidth===width&&gl.drawingBufferHeight===height&&
        !gl.getParameter(gl.READ_FRAMEBUFFER_BINDING)&&!gl.getParameter(gl.PIXEL_PACK_BUFFER_BINDING)&&
        !gl.getParameter(gl.PACK_ROW_LENGTH)&&!gl.getParameter(gl.PACK_SKIP_PIXELS)&&
        !gl.getParameter(gl.PACK_SKIP_ROWS)&&gl.getError()===gl.NO_ERROR)
      const data=new Uint8Array(width*height*4)
      gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,data)
      check(!gl.isContextLost()&&gl.getError()===gl.NO_ERROR)
      stage='SAMPLE'
      check(meshes>0&&int(triangles)&&triangles>=meshes)
      const rgb=i=>(data[i]<<16)|(data[i+1]<<8)|data[i+2]
      const bg=rgb(0),palette=new Set([bg])
      check([4*(width-1),4*width*(height-1),data.length-4].every(i=>rgb(i)===bg))
      let pixels=0
      for(let i=0;i<data.length;i+=4){
        const color=rgb(i)
        if(color===bg)continue
        pixels++
        if(palette.size<4096)palette.add(color)
      }
      const colors=palette.size
      check(pixels>0&&pixels<width*height&&colors>=2)
      stage='IMAGE'
      const png=canvas.toDataURL('image/png')
      check(png.startsWith('data:image/png;base64,')&&png.length<=12000022)
      frames.push({width,height,meshes,triangles,pixels,colors,png})
    }
    stage='MESH'
    for(const {original,mesh} of originals){
      check(original.parent===group&&original.geometry===mesh.geometry&&
        original.material===mesh.material&&original.matrixWorld.equals(mesh.matrixWorld))
    }
  }catch{failure=stage}
  finally{
    try{renderer?.dispose()}catch{failure='RELEASE'}
    if(gl){
      try{
        if(!gl.isContextLost())loss.loseContext()
        check(gl.isContextLost())
      }catch{failure='RELEASE'}
    }
  }
  if(failure)throw Error('LANDSCAPE_'+failure)
  return frames
})
