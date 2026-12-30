import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {heightSample} from './helmet-height-source.mjs'

const sha=s=>createHash('sha256').update(s).digest('hex')
const name='src/UI.tsx',entry='src/main.ts',calc='src/calc.ts',base='src/lib/base.ts'
const ns='import * as V from "three/webgpu";'
const defs=[
  'const scene={initial:new V.Vector3(2.5,1,4.5),a:0.5,b:1.5};',
  'const dy=0.25;',
  'new V.Vector3(scene.initial.x,get(scene.initial.x,scene.initial.z)+dy,scene.initial.z)',
  '',
  'export function init(arg:unknown){return arg}',
  '* as V','get','init',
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
function fixture(change=()=>{}){
  const d=defs.slice()
  change(d)
  d[3]='init('+d[2]+')'
  d[10]=d[8]
  d[12]=d[9]
  const caller=[ns,'import {a,b,c,d,e,f,get,h,i} from "./calc";','import {init} from "./main";',
    '// 非 ASCII 🪴',d[1],d[0],'throw Error("PRIVATE");','const mount=()=>['+d[3]+'];',
    'const icon=<aside/>;'].join('\n')
  const files={
    [entry]:d[4],
    [calc]:d[11]+'\n'+d[10]+'\nexport const a=1,b=2,c=3,d=4,e=5,f=6,h=7,i=8;',
    [base]:[18,14,19,17,16,15,13].map(i=>d[i-1]).join('\n')+'\nthrow 777;',
  }
  return {caller,files,pins:d.map(sha)}
}
function run(f=fixture()){
  return heightSample({entry,files:f.files},name,f.caller,f.pins,['size','World','init'])
}

test('original byte ranges, import declarations and asymmetric axes yield a finite height',()=>{
  const s=run()
  assert.equal(s.iterations,5)
  assert.equal(s.divisions,6)
  // Each pair=13, r=8, curve=1. Five cycles of 22 plus 10+8+13+1+1+2.
  const expected=Buffer.alloc(40)
  ;[2.5,4.5,145,0.25,145.25].forEach((x,i)=>expected.writeDoubleBE(x,i*8))
  assert.equal(s.coordinates,sha(expected))
  assert.equal(s.internal,12)
  assert.equal(s.methods,14)
  assert.deepEqual(run(),s)
  const alsoReset=fixture()
  alsoReset.caller+='\nconst reset=()=>'+defs[2]+';'
  assert.deepEqual(run(alsoReset),s)
})
test('byte changes, aliasing, wrong-axis operands and reordered forwarding fail closed',()=>{
  const reject=f=>assert.throws(()=>run(f),e=>/^HEIGHT_[A-Z_]+$/.test(e.message))
  for(const edit of [
    d=>d[2]=d[2].replace('get(scene.initial.x','get(scene.initial.z'),
    d=>d[2]=d[2].replace('+dy','-dy'),
    d=>d[2]=d[2].replace('Vector3','Other'),
    d=>d[8]=d[8].replace('hill(x,z)','hill(z,x)'),
    d=>d[11]=d[11].replace('{hill}','{hill as hill}'),
    d=>d[17]=d[17].replace('d:7','d:0'),
    d=>d[18]=d[18].replace('Math.imul','Math.max'),
  ])reject(fixture(edit))
  for(const edit of [
    f=>f.caller=f.caller.replace('f,get','get,f'),
    f=>f.caller=f.caller.replace('()=>','(scene)=>'),
    f=>f.caller=f.caller.replace('()=>','(init)=>'),
    f=>f.caller=f.caller.replace('const mount','scene.initial.x=6;const mount'),
    f=>f.caller=f.caller.replace('const mount','const v=scene.initial;v.x=6;const mount'),
    f=>f.caller=f.caller.replace('const mount','const s={scene};const mount'),
    f=>f.caller=f.caller.replace('const mount','scene.initial.setX(6);const mount'),
    f=>f.caller+='\nconst again=init;const other=()=>[again(new V.Vector3(1,2,3))];',
    f=>f.caller+='\n(init)(1);',
    f=>f.caller+='\nimport {init as second} from "./main";second(0);',
    f=>f.files[base]+='\nterms.start=9;',
    f=>f.files[base]+='\nconst alias=terms;',
    f=>f.files[base]+='\npair=hill;',
    f=>f.files[base]+='\nconst other=pair;',
    f=>f.caller=f.caller.replace('./main','./other'),
    f=>f.files[base]+='\nconst Math=0;',
    f=>f.pins[1]=sha('changed'),
    f=>f.pins[4]=f.pins[0],
    f=>f.files[calc]=f.files[calc].replace('return','return  '),
  ]){
    const f=fixture()
    edit(f)
    reject(f)
  }
})

const directory=process.env.MAOE_PINNED_LIBRARY
const filesOfLibrary=['LICENSE','package.json','build/three.webgpu.js','build/three.core.js','build/three.tsl.js']
const near=s=>fileURLToPath(new URL(s,import.meta.url))
const hashes=table=>Object.fromEntries(Object.entries(table).map(([key,v])=>[key,sha(v)]))

function invoke(tool,flags,input,status=0){
  const run=spawnSync(near('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node'),
    ['--max-old-space-size=512',near('./helmet-'+tool+'.mjs'),...flags],
    {input:typeof input==='string'?input:JSON.stringify(input),timeout:180000,encoding:'utf8',
      maxBuffer:4096,env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'}})
  assert.ok(run.stderr===''&&!run.signal&&!run.error)
  assert.ok(!/PRIVATE|\.ts|three|src\/|__maoe/.test(run.stdout))
  const result=JSON.parse(run.stdout)
  assert.equal(run.status,status,/^[A-Z_]+$/.test(result.code)?result.code:'unexpected response')
  return result
}

test('CLI does not disclose input or compile on malformed envelopes',()=>{
  for(const v of ['PRIVATE','{"caller":"PRIVATE"}','{}','{"pins":null}']){
    const res=invoke('height',['--spawn-height'],v,2)
    assert.deepEqual(res,{code:'HEIGHT_INPUT'})
  }
  assert.deepEqual(invoke('height',[],{},2),{code:'HEIGHT_MODE'})
})

test('end to end: rebuild both worker proofs and the world proof without starting any of them',
  {skip:!directory},()=>{
    const lib=Object.fromEntries(filesOfLibrary.map(k=>[k,readFileSync(join(directory,k),'utf8')]))
    const cc=fixture()
    const bootstrap=ns+
      'import {a,b,c,d,e,f,get,h,i} from "./calc";'+
      'import {hill,terms,pair} from "./lib/base";'+
      'export const sample={x:1,y:2,z:3};export class Space{}'+
      'export function init(arg:unknown){'+
      'const p=new V.Group(),q=new V.MeshBasicNodeMaterial(),r=new V.Vector3(),s=new V.Vector3();'+
      'const t=new V.Data3DTexture(),g=new V.BufferGeometry(),j=new V.BufferGeometry();'+
      'const buf=['+Array(8).fill('new V.BufferAttribute(new Float32Array(3),3)').join(',')+'];'+
      'const shapes=[new V.Mesh(g,q),new V.Mesh(j,q),new V.Sphere(r),new V.Box3(r,s)];'+
      't.format=V.RedFormat;t.magFilter=V.NearestFilter;t.wrapS=V.RepeatWrapping;'+
      'const k=navigator.hardwareConcurrency,v=performance.now();'+
      'const w=new Worker(new URL("./one.ts",import.meta.url));'+
      'const y=new Worker(new URL("./two.ts",import.meta.url));return [w,y,p,t,buf,shapes,k,v]}'
    cc.pins[4]=sha(bootstrap.slice(bootstrap.indexOf('export function')))
    const mesh='src/one.ts',detail='src/two.ts'
    const shared={[calc]:cc.files[calc],[base]:cc.files[base]}
    const m={[mesh]:'import {get} from "./calc";self.onmessage=e=>self.postMessage(get(e.data,1));',...shared}
    const d={[detail]:'import {act} from "./a";self.onmessage=e=>self.postMessage(act(e.data));',
      'src/a.ts':ns+'import {shade} from "./b";export const act=(x:number)=>new V.Vector3(x,shade,1).x;',
      'src/b.ts':ns+'import {amount} from "./c";export const shade=new V.Color(amount).r;',
      'src/c.ts':'import {get} from "./calc";export const amount=get(0,1);',...shared}
    const files={[entry]:bootstrap,...m,...d}
    const record=(key,map,l)=>{
      const sha256=hashes(map)
      const rec=invoke('modules',l?['--worker-library-proof']:[],
        {entry:key,files:map,workerProof:true,sha256,library:l})
      return {entry:key,sha256,digest:rec.sha256,bytes:rec.bytes}
    }
    const history={mesh:record(mesh,m),detail:record(detail,d,lib),
      librarySha256:sha(JSON.stringify([...filesOfLibrary].sort().map(k=>[k,sha(lib[k])])))}
    const original={entry,mesh,detail,files,sha256:hashes(files),library:lib,history}
    original.binding=invoke('dual',['--scene-workers-proof'],original).binding
    const {binding,hostSha256,bytes}=invoke('modules',['--scene-host-proof'],original)
    const host={original,binding,hostSha256,bytes},caller=cc.caller,pins=cc.pins
    const cmd=input=>invoke('height',['--spawn-height'],input,2)
    const req={host,name,caller,sha256:sha(caller),pins}
    const good=invoke('height',['--spawn-height'],req)
    assert.equal(good.factoryCalled,false)
    assert.equal(good.workers,0)
    assert.deepEqual(good.observation,run())
    assert.equal(good.proof,sha(JSON.stringify(['spawn-height',1,binding,hostSha256,
      name,sha(caller),pins,good.observation])))
    assert.deepEqual(cmd({...req,host:{...host,bytes:bytes+1}}),{code:'HEIGHT_INPUT'})
    assert.deepEqual(cmd({...req,caller:caller+' '}),{code:'HEIGHT_CALLER'})
    assert.deepEqual(cmd(JSON.stringify(req).replace('"name":','"name":"PRIVATE","name":')),
      {code:'HEIGHT_FIELDS'})
  })
