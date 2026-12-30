// Controller-owned entry. Only the source-locked scene and fixed local modules
// may be imported. Do not change camera, positions, playback or render cadence.
(async function(options){
  'use strict'
  const {models,textures,width,height}=options
  let stage='MODULE',observer,teardown,readyCalls=0,getCalls=0
  const must=x=>{if(!x)throw Error(stage)}
  const close=async()=>{
    let direct=false
    try{
      if(teardown){
        teardown()
        const state=observer.sample()
        direct=state.rendererDisposed&&state.scopeDisposed
      }
    }finally{
      if(observer)await observer.close()
    }
    const report=observer.sample()
    must(direct&&report.rendererDisposed&&report.scopeDisposed&&report.contextLost&&!report.error)
    return true
  }
  let observed
  try{
    const THREE=await import('three')
    const {GLTFLoader}=await import('./examples/jsm/loaders/GLTFLoader.js')
    const {make}=await import('./scene.js')
    const platform=__PLATFORM__
    const instrument=__OBSERVER__
    const canvas=document.querySelector('canvas'),api=Object.freeze({})
    const decoder=window.MeshoptDecoder
    stage='DECODER'
    must(decoder?.supported===true&&decoder.ready instanceof Promise&&
      typeof decoder.decodeGltfBuffer==='function')
    let ready=false
    const wait=async()=>{
      must(++readyCalls===1)
      await decoder.ready
      ready=true
      return true
    }
    const get=()=>{
      must(++getCalls===1&&ready)
      return decoder
    }
    const create=(c,opts)=>{
      const values=Object.values(opts)
      const rect=values.find(v=>v!==api)
      must(c===canvas&&values.includes(api)&&values.length===2&&rect&&
        rect.width===width&&rect.height===height&&rect.left===0&&rect.top===0&&!observer)
      observer=instrument(THREE,GLTFLoader,platform,c,1,models,textures)
      return observer.scope
    }
    stage='FACTORY'
    const [factory]=make(create,wait,get)
    const result=factory(api,{height,left:0,node:canvas,top:0,width})
    const slots=Object.values(result)
    must(observer&&slots.length===15&&slots[0]===observer.scope&&typeof slots[14]==='function')
    teardown=()=>Reflect.apply(slots[14],result,[])
    stage='LOAD'
    // Two further original draws after callbacks settle. The observer never
    // calls render itself. A loading callback alone does not imply a frame.
    const deadline=performance.now()+60000
    let start=null,first=null,settled
    do{
      await new Promise(resolve=>setTimeout(resolve,100))
      const s=observer.sample()
      if(s.error){stage=s.error;throw Error(stage)}
      if(s.renders&&!first)first=s.renders
      must(!s.contextLost&&!s.rendererDisposed&&!s.scopeDisposed&&!window.__maoeDenied)
      if(s.modelLoaded===2&&s.textureLoads>0&&s.textureLoads===s.textureLoaded&&s.renders){
        if(start===null)start=s.renders
        if(s.renders>=start+2&&s.sampledAt>start){settled=s;break}
      }else start=null
    }while(performance.now()<deadline)
    must(settled&&readyCalls===1&&getCalls===1&&ready&&window.MeshoptDecoder===decoder)
    stage='DRAW'
    const rect=canvas.getBoundingClientRect()
    must(canvas.isConnected&&canvas.width===width&&canvas.height===height&&
      rect.left===0&&rect.top===0&&rect.width===width&&rect.height===height)
    const {rendererDisposed,scopeDisposed,contextLost,error,...stats}=settled
    observed={first,settledAt:start,...stats}
    stage='RELEASE'
    return {
      observed,
      async finish(){
        try{
          const final=observer.sample()
          must(!final.error&&!final.contextLost&&final.modelLoads===stats.modelLoads&&
            final.textureLoads===stats.textureLoads)
          await close()
          return window.__maoeDenied===false
        }catch{return false}
      }
    }
  }catch{
    if(observer){try{await close()}catch{}}
    return {failure:stage}
  }
})
