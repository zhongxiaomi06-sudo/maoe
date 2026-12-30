// Match the decoded image via its pinned loader slot, never by color or a filename.
(function(THREE){
  'use strict'
  const images=new Set()
  let mesh=null,material=null,map=null,drawn=false,invalid=false
  function loaded(index,texture){
    if(index!==4)return
    if(!(texture instanceof THREE.Texture)||images.has(texture)||images.size>=2)invalid=true
    else images.add(texture)
  }
  function cutout(image){
    if(!image?.naturalWidth||!image.naturalHeight)return false
    const c=document.createElement('canvas')
    c.width=128
    c.height=64
    try{
      const ctx=c.getContext('2d')
      ctx.drawImage(image,0,0,c.width,c.height)
      const data=ctx.getImageData(0,0,c.width,c.height).data
      let clear=0,solid=0
      for(let i=3;i<data.length;i+=4){
        if(data[i]<12)clear++
        if(data[i]>244)solid++
      }
      return clear>16&&solid>16
    }finally{c.width=c.height=0}
  }
  function prepare(scene){
    if(invalid||images.size!==2)return
    let found=null
    scene.traverse(o=>{
      const m=o.material
      if(Array.isArray(m)){
        if(m.some(part=>images.has(part?.map)))invalid=true
        return
      }
      if(!images.has(m?.map))return
      if(found||!(o instanceof THREE.Mesh)||!(o.geometry instanceof THREE.BoxGeometry)||
         !(m instanceof THREE.MeshStandardMaterial)||m.alphaMap||m.alphaTest!==0||
         m.opacity!==1||!m.depthTest||m.blending!==THREE.NormalBlending)invalid=true
      found=o
    })
    if(invalid)return
    if(mesh){
      if(found!==mesh||found.material!==material||material.map!==map||
         !material.transparent||material.depthWrite)invalid=true
      return
    }
    if(!found)return
    const m=found.material
    if(m.transparent||!m.depthWrite||!cutout(m.map.image)){invalid=true;return}
    mesh=found
    material=m
    map=m.map
    // Leave the front rose planes, background and pick volumes untouched.
    m.transparent=true
    m.depthWrite=false
    m.needsUpdate=true
  }
  return {
    loaded,prepare,
    matches:(o,m)=>mesh!==null&&mesh===o&&material===m&&!invalid,
    finish:visible=>{drawn=visible},
    result:()=>!invalid&&drawn&&images.size===2&&mesh?.material===material&&
      material?.map===map&&material?.transparent&&!material.depthWrite&&material.depthTest
      ?{hedge:1,hedgeDrawn:1}:null
  }
})
