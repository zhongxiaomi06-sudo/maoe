// Rendering only. Reuse the loaded actor, the current camera and the original
// mesh geometry. This ray never participates in item selection or walking.
(function(THREE,actor,guest){
  const ray=new THREE.Raycaster()
  const box=new THREE.Box3(),top=new THREE.Box3(),post=new THREE.Box3()
  const centre=new THREE.Vector3(),eye=new THREE.Vector3(),toward=new THREE.Vector3()
  const pad=new THREE.Vector3(),foot=new THREE.Vector3()
  const samples=[[.78,0],[.5,0],[.24,0],[.64,.32],[.64,-.32]]
  let pair=null,posed=false
  const within=(child,group)=>{
    for(let p=child;p;p=p.parent)if(p===group)return true
    return false
  }
  function locate(){
    let scene=guest
    while(scene.parent)scene=scene.parent
    if(!scene.isScene||!within(actor,scene))return
    const slabs=[],legs=[],pairs=[]
    scene.traverseVisible(o=>{
      if(!o.isMesh||within(o,actor)||within(o,guest))return
      const m=o.material
      if(!m?.isMeshStandardMaterial||m.transparent||m.opacity!==1||!m.depthTest||
        !m.depthWrite||m.alphaTest||m.alphaMap||o.isInstancedMesh)return
      if(o.geometry.type==='BoxGeometry')slabs.push(o)
      if(o.geometry.type==='CylinderGeometry')legs.push(o)
    })
    for(const slab of slabs){
      top.setFromObject(slab)
      top.getSize(pad)
      if(pad.y<=0||3*pad.y>=Math.min(pad.x,pad.z))continue
      for(const leg of legs){
        if(leg.parent!==slab.parent)continue
        post.setFromObject(leg)
        post.getSize(foot)
        if(foot.y<=pad.y||Math.abs(top.min.y-post.max.y)>pad.y)continue
        top.getCenter(centre)
        post.getCenter(toward)
        if(Math.abs(centre.x-toward.x)>.1*pad.x||Math.abs(centre.z-toward.z)>.1*pad.z)continue
        pairs.push([slab,leg])
      }
    }
    if(pairs.length!==1)return
    pair=pairs[0].map(mesh=>{
      const original=mesh.material,veil=original.clone()
      veil.transparent=true
      veil.depthWrite=false
      veil.opacity=.12
      return {mesh,original,veil}
    })
  }
  function portrait(){
    posed=true
    for(const {mesh,original,veil} of pair||[]){
      if(mesh.material===original||mesh.material===veil){
        veil.opacity=0
        mesh.material=veil
      }
    }
  }
  function update(camera){
    if(posed)return
    if(!camera?.isPerspectiveCamera||!actor||!guest)return
    if(!pair)locate()
    if(!pair)return
    box.setFromObject(actor)
    camera.getWorldPosition(eye)
    let covered=false
    if(!box.isEmpty())for(const [part,side] of samples){
      box.getCenter(centre)
      centre.x+=(box.max.x-box.min.x)*side
      centre.y=box.min.y+(box.max.y-box.min.y)*part
      toward.subVectors(centre,eye)
      const distance=toward.length()
      if(!(distance>camera.near))continue
      ray.near=camera.near
      ray.far=distance
      ray.set(eye,toward.normalize())
      if(pair.some(({mesh})=>ray.intersectObject(mesh,false).length)){
        covered=true
        break
      }
    }
    for(const {mesh,original,veil} of pair){
      if(mesh.material===original||mesh.material===veil)mesh.material=covered?veil:original
    }
  }
  function release(){
    for(const {mesh,original,veil} of pair||[]){
      if(mesh.material===veil)mesh.material=original
      veil.dispose()
    }
    pair=null
  }
  return {update,portrait,release}
})
