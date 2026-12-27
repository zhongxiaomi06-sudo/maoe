// Explicit local integration check. Only a temporary dependency-only fixture
// is allowed. Never import the compiler in the host or invoke a package manager.
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {lstat,mkdir,mkdtemp,readdir,realpath,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join,sep} from 'node:path'
import {fileURLToPath} from 'node:url'
import {buildPreview} from '../../../web/composition-build.mjs'
import {materialize,verifyTree} from '../../../web/project-candidate.mjs'
import {digest} from '../../../web/studio-delegate.mjs'
import {adapter} from '../acceptance.mjs'

const source=process.argv[2]
const delayed=process.argv[3]==='--probe'
const canvas=delayed||process.argv[3]==='--canvas'
assert.equal(process.argv.length,canvas?4:3)
const temp=await realpath(tmpdir())
assert.ok(source&&[temp,'/private/tmp'].some(p=>source.startsWith(p+sep)))
assert.equal(await realpath(source),source)
const st=await lstat(source)
assert.ok(st.isDirectory()&&st.uid===process.getuid()&&(st.mode&0o777)===0o700)
assert.deepEqual(await readdir(source),['node_modules'])
const ui=fileURLToPath(new URL('../../../tools/composed_ui.py',import.meta.url))
const dir=await mkdtemp(join(temp,'maoe-offline-smoke-'))
try{
  const files={
    'package.json':JSON.stringify({name:'maoe-offline-smoke',private:true,version:'1.0.0',
      dependencies:{'@tarojs/cli':'4.2.0','@tarojs/plugin-framework-react':'4.2.0',
        '@tarojs/plugin-platform-h5':'4.2.0',react:'18.3.1','react-dom':'18.3.1',vite:'4.5.14'}}),
    'config/index.ts':"export default {projectName:'offline',designWidth:750,deviceRatio:{750:1},framework:'react',compiler:'vite',sourceRoot:'src',outputRoot:'dist-h5',h5:{publicPath:'/',staticDirectory:'static'},mini:{}}",
    'src/app.ts':'export default function App({children}) { return children }',
    'src/app.config.ts':"export default defineAppConfig({pages:['pages/home/index']})",
    'src/pages/home/index.tsx':"import React from 'react';export default function Home(){return <button onClick={e=>e.currentTarget.textContent='OK'}>demo</button>}",
    'src/index.html':'<!doctype html><html><head><title>Test</title></head><body><div id="app"></div><script><%= htmlWebpackPlugin.options.script %></script></body></html>',
    'tsconfig.json':'{"compilerOptions":{"jsx":"react-jsx","moduleResolution":"node","target":"ES2020","esModuleInterop":true}}'
  }
  if(canvas)files['src/pages/home/index.tsx']=`
    import React from "react"
    import Taro from "@tarojs/taro"
    import {Canvas} from "@tarojs/components"
    export default function Home(){
      const [phase,setPhase]=React.useState('waiting')
      React.useEffect(()=>{
        const timer=setTimeout(()=>{
          Taro.createSelectorQuery().select("#plot").fields({node:true,size:true,rect:true},result=>{
            if(!result?.node||!(result.width>0&&result.height>0&&result.right>result.left))return
            const node=result.node
            if(typeof node.createImage!=='function'||!(node.createImage() instanceof Image))return
            let cancelled=true
            node.cancelAnimationFrame(node.requestAnimationFrame(()=>{cancelled=false}))
            const gl=node.getContext("webgl")
            if(!gl)return
            gl.clearColor(0,1,0,1)
            gl.clear(gl.COLOR_BUFFER_BIT)
            node.requestAnimationFrame(()=>{if(cancelled)setPhase('ready')})
          }).exec()
        },120)
        return ()=>clearTimeout(timer)
      },[])
      return <><button style={{width:'220px',height:'90px'}} id={phase}
        onClick={()=>setPhase(phase==='ready'?'confirmed':'done')}>{phase}</button>
        <Canvas id="plot" canvasId="plot" type="webgl"
        style={{width:"140px",height:"90px"}} /></>
    }`
  if(delayed){
    const page='src/pages/home/index.tsx'
    // Query before mounting. Keep the real first layout hidden until a
    // second update. Neither the SDK nor the test supplies a fake result.
    files[page]=files[page]
      .replace('React.useEffect(()=>{',`
        const [mounted,setMounted]=React.useState(false)
        const [shown,setShown]=React.useState(false)
        React.useEffect(()=>{
          const mount=setTimeout(()=>setMounted(true),320)
          const show=setTimeout(()=>setShown(true),600)
          return ()=>{clearTimeout(mount);clearTimeout(show)}
        },[])
        React.useEffect(()=>{`)
      .replace('<Canvas id=', '{mounted&&<Canvas id=')
      .replace('style={{width:"140px"', 'style={{display:shown?"block":"none",width:"140px"')
      .replace('/></>', '/>}</>')
  }
  async function preview(name,h5Profile){
    const candidate={version:digest(JSON.stringify(files)),
      files:new Map(Object.entries(files).map(([p,data])=>[p,Buffer.from(data)]))}
    const original=join(dir,name)
    if(!h5Profile)await materialize(original,candidate)
    let checks=0
    const result=await buildPreview({dir,source,candidate,adapter,h5Profile,seal:digest(name+candidate.version),
      verify:async()=>{await verifyTree(original,candidate);checks++}})
    assert.equal(checks,result.ok?3:2)
    return result
  }
  async function probe(result){
    assert.equal(result.ok,true,result.reason)
    const shots=await mkdtemp(join(dir,'probe-'))
    const check=spawnSync('/opt/homebrew/bin/python3',['-IB',ui,result.directory,shots],{
      cwd:'/',env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},timeout:65000,maxBuffer:8192,
      input:JSON.stringify({dist:result.dist,entry:'index.html',steps:[],diagnose:true,
        wait:delayed?{when:'before',ms:2200}:undefined})})
    const report=JSON.parse(check.stdout)
    assert.equal(check.status,0,report.code)
    return report.diagnostic.after
  }
  const base=await preview('valid')
  if(canvas){
    const initial=await probe(base)
    assert.equal(initial.canvas,'SIZED')
    assert.deepEqual(initial.contexts.webgl,[])
  }
  const host=canvas?await preview('valid','taro-canvas-host-420'):base
  const valid=delayed?await preview('valid','taro-canvas-probe-420'):host
  if(canvas){
    assert.equal(valid.observationOnly,true)
    assert.equal(valid.dependencies,base.dependencies)
    assert.notEqual(valid.evidence,base.evidence)
    assert.notEqual(valid.dist,base.dist)
    const final=await probe(valid)
    assert.deepEqual(final.contexts.webgl,['OK'])
    if(delayed){
      assert.equal(host.observationOnly,true)
      assert.equal(host.dependencies,valid.dependencies)
      assert.notEqual(host.dist,valid.dist)
      assert.notEqual(host.evidence,valid.evidence)
      const earlier=await probe(host)
      assert.equal(earlier.canvas,'SIZED')
      assert.deepEqual(earlier.contexts.webgl,[])
      assert.deepEqual(final.selector,{untrusted:true,query:'OBSERVED',callback:'OBSERVED',
        node:'PRESENT',width:'POSITIVE',height:'POSITIVE'})
    }
  }
  assert.equal(valid.ok,true,[valid.code,valid.stage,valid.reason].join(' '))
  const shots=join(dir,'shots')
  await mkdir(shots,{mode:0o700})
  const steps=[{action:'tap',selector:canvas?'#ready':'button'}]
  if(canvas)steps.push({action:'tap',selector:'#confirmed'})
  const check=spawnSync('/opt/homebrew/bin/python3',['-IB',ui,valid.directory,shots],{
    cwd:'/',env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},timeout:65000,maxBuffer:8192,
    input:JSON.stringify({dist:valid.dist,entry:'index.html',steps,
      wait:canvas?{when:'before',ms:5000,selector:'#ready'}:undefined})})
  const observation=JSON.parse(check.stdout)
  assert.equal(check.status,0,observation.code)
  if(canvas)assert.equal(observation.wait.state,'VISIBLE')
  const {dist,actions,loaded,stable,changed,accepted}=observation
  assert.deepEqual({dist,actions,loaded,stable,changed,accepted},
    {dist:valid.dist,actions:steps.length,loaded:true,stable:true,changed:true,accepted:false})

  files['config/index.ts']=files['config/index.ts'].replace('designWidth:750',"designWidth:'bad'")
  const bad=await preview('invalid')
  assert.equal(bad.ok,false)
  assert.equal(bad.reason,'CONFIG')
  assert.equal(bad.dependencies,valid.dependencies)
  assert.equal(bad.directory,undefined)
  console.log(JSON.stringify({files:valid.files,dist,actions,loaded,stable,changed,accepted,invalid:bad.reason}))
}finally{
  await rm(dir,{recursive:true,force:true})
}
