// Synthetic three-root world used only by the isolated terrain tests. Importing
// this file does not read the vendor tree or run any compiler, browser or game.
import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {lstatSync,readFileSync} from 'node:fs'
import {isAbsolute,join} from 'node:path'
import {fileURLToPath} from 'node:url'

const near=s=>fileURLToPath(new URL(s,import.meta.url))
const node=near('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node')
const sha=text=>createHash('sha256').update(text).digest('hex')
const hashes=files=>Object.fromEntries(Object.entries(files).map(([k,v])=>[k,sha(v)]))
const paths=['LICENSE','package.json','build/three.webgpu.js','build/three.core.js','build/three.tsl.js']
const name='src/UI.tsx',entry='src/main.ts',calc='src/calc.ts',base='src/lib/base.ts'
const mesh='src/one.ts',detail='src/two.ts'
const ns='import * as V from "three/webgpu";'

function receipt(tool,args,data){
  const child=spawnSync(node,['--max-old-space-size=512',near('./helmet-'+tool+'.mjs'),...args],{
    input:JSON.stringify(data),timeout:180000,maxBuffer:4096,encoding:'utf8',
    env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},
  })
  if(child.error||child.signal||child.stderr!=='')throw Error('FIXTURE_PROCESS')
  let out
  try{out=JSON.parse(child.stdout)}catch{throw Error('FIXTURE_RESULT')}
  if(child.status!==0)throw Error('FIXTURE_'+tool+'_'+(/^[A-Z_]{1,48}$/.test(out?.code)?out.code:'FAILED'))
  if(out.accepted!==false)throw Error('FIXTURE_RECEIPT')
  return out
}

function record(entry,files,library){
  const sha256=hashes(files)
  const r=receipt('modules',library?['--worker-library-proof']:[],
    {workerProof:true,entry,files,sha256,library})
  if(r.status!=='static'||r.executed!==false)throw Error('FIXTURE_WORKER')
  return {entry,sha256,digest:r.sha256,bytes:r.bytes}
}

// The host profile has two geometry construction sites. Each consumes one
// genuine worker reply, never reusing an attribute across meshes.
const build=`{
  const g=new V.BufferGeometry()
  g.setAttribute('position',new V.BufferAttribute(data.position,3))
  g.setAttribute('normal',new V.BufferAttribute(data.normal,3))
  g.setAttribute('color',new V.BufferAttribute(data.color,3))
  g.setIndex(new V.BufferAttribute(data.index,1))
  g.boundingBox=newBox()
  g.boundingSphere=newSphere()
  g.computeBoundingBox()
  g.computeBoundingSphere()
  world.group.add(new V.Mesh(g,material))
}`
const factory=`export function init(arg:V.Vector3){
  const origin=new V.Vector3(),corner=new V.Vector3()
  if(!(arg instanceof origin.constructor)||arg.x!==2.5||arg.y!==145.25||arg.z!==4.5)throw 1
  const world=new Space()
  const material=new V.MeshBasicNodeMaterial()
  const newBox=()=>new V.Box3(origin.clone(),corner.clone())
  const newSphere=()=>new V.Sphere(origin.clone())
  const k=Math.min(4,Math.max(2,navigator.hardwareConcurrency-1))
  const workers=[]
  for(let i=0;i<k;i++)workers.push(new Worker(new URL("./one.ts",import.meta.url)))
  const extra=new Worker(new URL("./two.ts",import.meta.url))
  const tasks=workers.map((w,i)=>new Promise((resolve,reject)=>{
    w.onerror=reject
    w.onmessage=({data})=>{
      if(data.task!==i){reject(2);return}
      if(i%2===0)${build}else${build}
      resolve(i)
    }
    w.postMessage({task:i,x:arg.x,y:arg.y,z:arg.z})
  }))
  tasks.push(new Promise((resolve,reject)=>{
    extra.onerror=reject
    extra.onmessage=({data})=>data===arg.x?resolve(data):reject(3)
    extra.postMessage(arg.x)
  }))
  return Promise.all(tasks).then(()=>world)
}`
const bootstrap=ns+`
import {a,b,c,d,e,f,get,h,i} from "./calc";
import {hill,terms,pair} from "./lib/base";
export const sample={x:1,y:2,z:3}
export class Space {
  constructor(){
    this.group=new V.Group()
    this.started=performance.now()
    const texture=new V.Data3DTexture(new Uint8Array(1),1,1,1)
    texture.format=V.RedFormat
    texture.magFilter=V.NearestFilter
    texture.wrapS=V.RepeatWrapping
    this.texture=texture
  }
}
`+factory

const meshSource=`
import {get} from "./calc";
self.onmessage=({data})=>{
  const {x,y,z,task}=data
  if(get(x,z)+0.25!==y)throw 4
  const u=x+task
  const position=new Float32Array([u,y,z,u,y,z+1,u+1,y,z])
  const normal=new Float32Array([0,1,0,0,1,0,0,1,0])
  const color=new Float32Array([1,0,0,0,1,0,0,0,1])
  const index=new Uint32Array([0,1,2])
  self.postMessage({task,position,normal,color,index},
    [position.buffer,normal.buffer,color.buffer,index.buffer])
}
`

function source(){
  const d=[
    'const scene={initial:new V.Vector3(2.5,1,4.5),a:0.5,b:1.5};',
    'const dy=0.25;',
    'new V.Vector3(scene.initial.x,get(scene.initial.x,scene.initial.z)+dy,scene.initial.z)',
    '',factory,'* as V','get','init',
    'export function get(x:number,z:number){return hill(x,z)}',
    'export function hill(x:number,z:number){return cycle(x,z,2)+cycle(x,z,3)+code(x,z)+r(x,z)-r(x,z)+r(x,z)+pair(x,z)+curve(x,z,1)+terms.start+terms.tail}',
    '',
    'import {hill} from "./lib/base";',
    '',
    'export function r(x:number,z:number){return Math.floor(x)+Math.floor(z)+terms.start*terms.tail}',
    'const curve=(x:number,z:number,k:number)=>{return (x+z)*k/terms.d};',
    'function cycle(x:number,z:number,k:number){let sum=0;for(let i=0;i<k;i++){sum+=curve(x,z,1)+pair(x,z)+r(x,z)}return sum}',
    'export function pair(x:number,z:number){return Math.max(x,z)+Math.min(x,z)+Math.hypot(3,4)+Math.max(0,Math.min(0,1))+Math.exp(0)+Math.sin(0)+Math.sin(Math.atan2(0,1))}',
    'export const terms={start:1,tail:2,d:7,e:1};',
    'function code(x:number,z:number){return Math.imul(1,2)+Math.imul(1,3)+Math.imul(1,4)+terms.e}',
  ]
  d[3]='init('+d[2]+')'
  d[10]=d[8]
  d[12]=d[9]
  const caller=[ns,'import {a,b,c,d,e,f,get,h,i} from "./calc";','import {init} from "./main";',
    d[1],d[0],'throw Error("PRIVATE");','const mount=()=>['+d[3]+'];','const icon=<aside/>;'].join('\n')
  const shared={
    [calc]:d[11]+'\n'+d[10]+'\nexport const a=1,b=2,c=3,d=4,e=5,f=6,h=7,i=8;',
    [base]:[18,14,19,17,16,15,13].map(i=>d[i-1]).join('\n'),
  }
  const left={[mesh]:meshSource,...shared}
  const right={[detail]:'import {act} from "./a";self.onmessage=e=>self.postMessage(act(e.data));',
    'src/a.ts':ns+'import {shade} from "./b";export const act=(x:number)=>new V.Vector3(x,shade,1).x;',
    'src/b.ts':ns+'import {amount} from "./c";export const shade=new V.Color(amount).r;',
    'src/c.ts':'import {get} from "./calc";export const amount=get(0,1);',...shared}
  return {caller,pins:d.map(sha),left,right}
}

export function example(){
  const dir=process.env.MAOE_PINNED_LIBRARY
  if(!dir||!isAbsolute(dir)||![dir,join(dir,'build')].every(p=>lstatSync(p).isDirectory()))
    throw Error('FIXTURE_LIBRARY')
  const library=Object.fromEntries(paths.map(k=>{
    const path=join(dir,k)
    if(!lstatSync(path).isFile())throw Error('FIXTURE_LIBRARY')
    return [k,readFileSync(path,'utf8')]
  }))
  const {caller,pins,left,right}=source()
  const history={mesh:record(mesh,left),detail:record(detail,right,library),
    librarySha256:sha(JSON.stringify([...paths].sort().map(k=>[k,sha(library[k])])))}
  const files={[entry]:bootstrap,...left,...right}
  const original={entry,mesh,detail,files,sha256:hashes(files),library,history}
  original.binding=receipt('dual',['--scene-workers-proof'],original).binding
  const {binding,hostSha256,bytes}=receipt('modules',['--scene-host-proof'],original)
  const host={original,binding,hostSha256,bytes}
  const height={host,name,caller,sha256:sha(caller),pins}
  const out=receipt('height',['--spawn-height'],height)
  const expected=Buffer.alloc(40)
  ;[2.5,4.5,145,0.25,145.25].forEach((v,i)=>expected.writeDoubleBE(v,i*8))
  if(out.status!=='observed'||out.factoryCalled!==false||out.workers!==0||
     out.observation?.coordinates!==sha(expected)||!(/^[a-f0-9]{64}$/.test(out.proof)))
    throw Error('FIXTURE_HEIGHT')
  return {height,proof:out.proof}
}
