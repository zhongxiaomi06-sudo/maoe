// Only the final canvas pass gets this pose. The two glTF rigs face +X and
// +Z respectively. Keep the walking transforms intact, including parent yaw.
export function portraitPose(THREE,actor,guest,camera){
  const {Vector3,Matrix4,Box3}=THREE
  camera.updateWorldMatrix(true,false)
  const right=new Vector3(1,0,0).transformDirection(camera.matrixWorld)
  right.y=0
  if(right.lengthSq()<1e-8)return null
  right.normalize()
  const toward=new Vector3(-right.z,0,right.x)
  const pair=[actor,guest].map((root,i)=>{
    root.updateWorldMatrix(true,true)
    const box=new Box3().setFromObject(root)
    const foot=box.getCenter(new Vector3())
    foot.y=box.min.y
    const front=new Vector3(1-i,0,i).transformDirection(root.matrixWorld)
    return {root,foot,front,height:box.max.y-box.min.y,
      saved:new Matrix4(),parentInverse:new Matrix4()}
  })
  if(pair.some(p=>!(p.height>0&&Number.isFinite(p.height))))return null
  const mid=pair[0].foot.clone().lerp(pair[1].foot,.5)
  const side=pair[0].foot.dot(right)>=pair[1].foot.dot(right)?1:-1
  const gap=.90*Math.max(...pair.map(p=>p.height))
  pair.forEach((p,i)=>{
    const sign=i?-side:side
    const face=toward.clone().multiplyScalar(.8).addScaledVector(right,-.6*sign)
    p.angle=Math.atan2(p.front.z*face.x-p.front.x*face.z,p.front.dot(face))
    p.to=mid.clone().addScaledVector(right,sign*gap*.5)
    p.to.y=p.foot.y
  })
  const pivot=new Vector3(),move=new Matrix4(),turn=new Matrix4(),offset=new Matrix4()
  return (mix,draw)=>{
    if(!mix)return draw()
    let applied=0
    try{
      for(const p of pair){
        const {root,foot,saved,parentInverse}=p
        root.updateWorldMatrix(true,false)
        saved.copy(root.matrix)
        p.auto=root.matrixAutoUpdate
        parentInverse.identity()
        if(root.parent)parentInverse.copy(root.parent.matrixWorld).invert()
        pivot.lerpVectors(foot,p.to,mix)
        move.makeTranslation(pivot).multiply(turn.makeRotationY(mix*p.angle))
          .multiply(offset.makeTranslation(-foot.x,-foot.y,-foot.z))
        root.matrixAutoUpdate=false
        applied++
        root.matrix.multiplyMatrices(parentInverse,move).multiply(root.matrixWorld)
        root.updateMatrixWorld(true)
      }
      return draw()
    }finally{
      while(applied){
        const {root,saved,auto}=pair[--applied]
        root.matrix.copy(saved)
        root.matrixAutoUpdate=auto
        root.updateMatrixWorld(true)
      }
    }
  }
}

// Use the lowest band of the posed vertices, including skinning. An accessory
// or outstretched arm can shift the centre of a whole-model box off the feet.
function footprint(T,root){
  root.updateWorldMatrix(true,true)
  const box=new T.Box3().setFromObject(root,true)
  const height=box.max.y-box.min.y
  if(!(height>0&&Number.isFinite(height)))return null
  const feet=new T.Box3(),v=new T.Vector3()
  root.traverseVisible(part=>{
    const count=part.geometry?.attributes?.position?.count
    if(!part.isMesh||part.isInstancedMesh||!count)return
    for(let i=0;i<count;i++){
      part.getVertexPosition(i,v).applyMatrix4(part.matrixWorld)
      if(v.y<=box.min.y+.055*height)feet.expandByPoint(v)
    }
  })
  if(feet.isEmpty())return null
  const point=feet.getCenter(v)
  point.y=feet.min.y+.006*height
  return {root,point:root.worldToLocal(point),height}
}

// A transparent map can still write an opaque lawn into the depth buffer.
// Measure horizontal textured surfaces once, before adding our own layer.
// Keep the depth test so the figures continue to occlude the contact patch.
function lawnSurfaces(T,scene){
  const planes=[]
  let order=0
  scene.traverseVisible(node=>{
    if(node.isGroup||node.isMesh)order=Math.max(order,node.renderOrder)
    if(!node.isMesh||node.isSkinnedMesh||node.isInstancedMesh)return
    const {geometry,material:m}=node
    if(!m?.map||!m.visible||!m.depthTest||!m.depthWrite||!m.transparent||m.opacity<=0)return
    const vertices=geometry?.attributes?.position
    if(!vertices||vertices.count>4096)return
    node.updateWorldMatrix(true,false)
    const bounds=new T.Box3().setFromBufferAttribute(vertices).applyMatrix4(node.matrixWorld)
    const {x,y,z}=bounds.getSize(new T.Vector3())
    if(Math.min(x,z)>0&&y<=Math.min(x,z)*1e-5)planes.push(bounds)
  })
  return {planes,order:order+1}
}

function floorHeight(point,height,planes){
  let y=point.y
  for(const {min,max} of planes){
    if(max.y<=y||max.y-point.y>.2*height||Math.min(max.x-min.x,max.z-min.z)<height)continue
    if(point.x<min.x||point.x>max.x||point.z<min.z||point.z>max.z)continue
    y=max.y+.004*height
  }
  return y
}

// The wider penumbra and the compact centre share a texture. Use the same
// perspective and depth buffer as the figures. Never leave a pickable mesh.
export function portraitShadows(T,actor,guest,camera){
  const soles=[actor,guest].map(root=>footprint(T,root))
  if(soles.some(s=>!s))return null
  const width=96,pixels=new Uint8Array(width*width*4)
  for(let i=0;i<width*width;i++){
    const x=(i%width+.5)*2/width-1,y=(Math.floor(i/width)+.5)*2/width-1
    const a=Math.max(0,1-x*x-y*y)
    pixels.set([255,255,255,Math.round(255*(.62*a*a+.38*a**9))],i*4)
  }
  const map=new T.DataTexture(pixels,width,width)
  map.minFilter=map.magFilter=T.LinearFilter
  map.needsUpdate=true
  const material=new T.MeshBasicMaterial({color:0x334b29,map,transparent:true,
    depthWrite:false,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1,
    toneMapped:false})
  const geometry=new T.PlaneGeometry(1,1)
  const across=new T.Vector3(1,0,0).transformDirection(camera.matrixWorld)
  const yaw=Math.atan2(-across.z,across.x)
  const shapes=soles.map(({height})=>{
    const mesh=new T.Mesh(geometry,material)
    mesh.rotation.set(-Math.PI/2,yaw,0,'YXZ')
    mesh.scale.set(height*.83,height*.56,1)
    mesh.raycast=()=>{}
    mesh.matrixAutoUpdate=false
    return mesh
  })
  const inverse=new T.Matrix4()
  const layer=new T.Group()
  layer.add(...shapes)
  let lawn,disposed=false
  function paint(scene,mix,draw){
    if(disposed||!mix)return draw()
    lawn??=lawnSurfaces(T,scene)
    layer.renderOrder=lawn.order
    inverse.copy(scene.matrixWorld).invert()
    material.opacity=.47*mix
    try{
      shapes.forEach((mesh,i)=>{
        const {point,root,height}=soles[i]
        mesh.position.copy(point).applyMatrix4(root.matrixWorld)
        mesh.position.y=floorHeight(mesh.position,height,lawn.planes)
        mesh.renderOrder=lawn.order
        mesh.updateMatrix()
        mesh.matrix.premultiply(inverse)
      })
      scene.add(layer)
      return draw()
    }finally{
      layer.removeFromParent()
    }
  }
  function dispose(){
    if(disposed)return
    disposed=true
    layer.clear()
    geometry.dispose()
    material.dispose()
    map.dispose()
  }
  return {paint,dispose}
}
