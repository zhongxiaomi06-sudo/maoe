// A GLTF can replace a marked placeholder with unmarked, independently
// drawn children. Preserve the original non-recursive pick and its result.
(function(THREE){
  'use strict'
  let root,property,current,expected,boundTo,report
  const must=(ok,code)=>{if(!ok)throw Error(code)}
  function learn(objects,ids,person){
    must(!property&&objects.length===3&&new Set(objects).size===3,'IDENTITY')
    const keys=objects.map((o,i)=>{
      const matches=Object.keys(o.userData).filter(k=>o.userData[k]===ids[i])
      must(matches.length===1,'IDENTITY')
      return matches[0]
    })
    const [key]=keys
    must(new Set(keys).size===1&&/^[A-Za-z_$][a-zA-Z0-9_$]{0,63}$/.test(key)&&
      !key.startsWith('__')&&key!=='prototype'&&!(key in Object.prototype),'IDENTITY')
    property=key
    expected=person
  }
  function pick(person,u,v,camera,invoke){
    must(!boundTo&&property&&person===expected&&root?.isObject3D&&current,'TARGET')
    let scene=root
    while(scene.parent)scene=scene.parent
    must(scene.isScene&&camera===current.camera,'CAMERA')
    const candidates=[]
    let registered=false
    root.traverse(o=>{
      must(o.userData&&!(property in o.userData),'CONFLICT')
    })
    scene.traverse(o=>{if(o.userData?.[property]===person)registered=true})
    must(!registered,'CONFLICT')
    scene.traverseVisible(o=>{
      if(!o.isMesh||!current.objects.has(o))return
      for(let a=o;a;a=a.parent)if(a===root){candidates.push(o);break}
    })
    must(candidates.length>0&&candidates.length<=128,'VISIBLE')
    const ray=new THREE.Raycaster()
    ray.setFromCamera(new THREE.Vector2(2*u-1,1-2*v),camera)
    const hit=ray.intersectObjects(candidates,false)[0]
    must(hit&&candidates.includes(hit.object)&&Number.isFinite(hit.distance)&&hit.distance>0,'MESH_MISS')
    const data=hit.object.userData
    let owners=0
    scene.traverse(o=>{if(o.userData===data)owners++})
    must(owners===1&&Object.getPrototypeOf(data)===Object.prototype&&
      Object.isExtensible(data)&&!(property in data),'CONFLICT')
    boundTo=data
    Object.defineProperty(data,property,{value:person,enumerable:true,configurable:true})
    try{
      must(data[property]===person,'BIND')
      return invoke()
    }finally{
      delete data[property]
      must(!(property in data),'CLEANUP')
      report={bound:1,unbound:1,meshHit:1}
    }
  }
  return {
    learn,pick,
    remember:o=>{must(!root&&o?.isObject3D,'IDENTITY');root=o},
    frame:(objects,camera)=>{current={objects,camera}},
    result:()=>report&&!(property in boundTo)?report:null
  }
})
