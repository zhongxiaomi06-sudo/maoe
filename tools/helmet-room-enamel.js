// Owner of the three temporary textures. Bind to currently drawn spheres
// only, then remove all hooks before the original renderer shuts down.
(function(THREE,observer,ids,paint){
  'use strict'
  let stage='ID',closed=false,error=''
  const rows=[]
  const must=ok=>{if(!ok)throw Error()}
  const shader=String.raw`
    vec3 roomRight=normalize(cross(vec3(0.,1.,0.),geometryViewDir));
    vec3 roomTop=cross(geometryViewDir,roomRight);
    vec2 roomPos=vec2(dot(normal,roomRight),dot(normal,roomTop));
    vec4 roomMark=texture2D(roomDecoration,roomPos*.5+.5);
    float roomLight=.81+.15*roomPos.y-.12*roomPos.x;
    vec2 roomD=roomPos-vec2(-.43,.63);
    vec3 roomVarnish=vec3(.32)*exp(-65.*dot(roomD,roomD));
    float roomEdge=1.-smoothstep(.92,.98,length(roomPos));
    vec3 roomTint=roomMark.rgb*roomLight+roomVarnish+totalEmissiveRadiance*.27;
    outgoingLight=mix(outgoingLight,roomTint,roomMark.a*roomEdge);
  `
  function release(){
    if(closed)return
    closed=true
    for(const row of rows){
      const {m,map}=row
      delete m.onBeforeCompile
      delete m.customProgramCacheKey
      m.needsUpdate=true
      map.dispose()
      map.image.width=map.image.height=0
      must(m.onBeforeCompile===THREE.Material.prototype.onBeforeCompile&&
           m.customProgramCacheKey===THREE.Material.prototype.customProgramCacheKey)
    }
  }
  function install(mesh,index){
    const m=mesh.material
    const bitmap=paint(index)
    must(bitmap instanceof HTMLCanvasElement&&!bitmap.isConnected&&bitmap.width===320&&bitmap.height===320)
    const map=new THREE.CanvasTexture(bitmap)
    const row={mesh,m,map,geometry:mesh.geometry,compiled:0}
    rows.push(row)
    map.colorSpace=THREE.SRGBColorSpace
    m.customProgramCacheKey=()=> 'roomEnamelV1'
    m.onBeforeCompile=program=>{
      const point='#include <opaque_fragment>'
      const code=program.fragmentShader
      if(code.split(point).length!==2||code.includes('roomDecoration')||
        'roomDecoration' in program.uniforms){error='PAINT';return}
      program.uniforms.roomDecoration={value:map}
      program.fragmentShader='uniform sampler2D roomDecoration;\n'+code.replace(point,shader+point)
      row.compiled++
    }
    row.hook=m.onBeforeCompile
    row.key=m.customProgramCacheKey
    m.needsUpdate=true
  }
  function intact(){
    if(error||closed||rows.length!==3)return false
    const [,spheres]=observer.current()
    return rows.every(({mesh,m,map,compiled,geometry,hook,key})=>
      compiled>0&&mesh.material===m&&m.map===null&&mesh.geometry===geometry&&
      spheres.has(mesh)&&map.image.width===320&&map.image.height===320&&
      m.onBeforeCompile===hook&&m.customProgramCacheKey===key)
  }
  async function start(){
    try{
      const [frame,spheres]=observer.current()
      const matched=new Map()
      for(const mesh of spheres){
        const tags=Object.values(mesh.userData).filter(k=>ids.includes(k))
        if(!tags.length)continue
        must(tags.length===1&&!matched.has(tags[0]))
        matched.set(tags[0],mesh)
      }
      must(matched.size===3)
      const targets=ids.map(id=>matched.get(id))
      stage='PAINT'
      const attached=new Set()
      for(const mesh of targets){
        const m=mesh.material
        must(mesh.geometry instanceof THREE.SphereGeometry&&m instanceof THREE.MeshStandardMaterial&&
          m.map===null&&!Object.hasOwn(m,'onBeforeCompile')&&!Object.hasOwn(m,'customProgramCacheKey')&&
          m.onBeforeCompile===THREE.Material.prototype.onBeforeCompile&&
          m.customProgramCacheKey===THREE.Material.prototype.customProgramCacheKey&&
          !attached.has(m))
        let uses=0,parent=mesh
        while(parent.parent)parent=parent.parent
        parent.traverse(o=>{
          if(o.material===m||Array.isArray(o.material)&&o.material.includes(m))uses++
        })
        must(parent.isScene===true&&uses===1)
        attached.add(m)
      }
      targets.forEach(install)
      const until=performance.now()+18000
      while(observer.current()[0]<frame+2&&performance.now()<until&&!error)
        await new Promise(resolve=>setTimeout(resolve,40))
      must(observer.current()[0]>=frame+2&&intact())
      return true
    }catch{return stage}
  }
  return {start,release,intact}
})
