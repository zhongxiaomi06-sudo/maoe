// Synthetic inventory only. No project code is imported or evaluated.
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'

const tool=fileURLToPath(new URL('./helmet-scene-graph.mjs',import.meta.url))
const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
const proof=(files,entry=Object.keys(files)[0],aliases={})=>({entry,files,
  sha256:Object.fromEntries(Object.entries(files).map(([k,v])=>[k,sha(v)])),aliases})
const one=text=>proof({'private-scene.tsx':text})
function run(request,refused=false,args=[]){
  const child=spawnSync(process.execPath,['--max-old-space-size=512',tool,...args],{
    input:typeof request==='string'||Buffer.isBuffer(request)?request:JSON.stringify(request),
    env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},timeout:30000,maxBuffer:32768,encoding:'utf8',
  })
  assert.ifError(child.error)
  assert.equal(child.stderr,'')
  assert.doesNotMatch(child.stdout,/private|MUST_NOT_RUN|Unknown|fiber|react|three|\.tsx?|\.jsx?|file:/i)
  assert.equal(child.status,refused?2:0,child.stdout)
  const result=JSON.parse(child.stdout)
  if(refused){
    assert.deepEqual(Object.keys(result),['code'])
    assert.match(result.code,/^GRAPH_[A-Z_]+$/)
    return result.code
  }
  const {status,sha256,executed,accepted,runnable,roots,ports,...counts}=result
  if(args.includes('--ports-proof')){
    assert.deepEqual(Object.keys(ports),['roots','sha256'])
    assert.equal(ports.sha256,sha(JSON.stringify(['scene-ports-v1',sha256,ports.roots])))
    assert.equal(ports.roots.length,roots.length)
    for(const [i,row] of ports.roots.entries()){
      assert.equal(row.role,i===0?'scene':i===1&&request.host?'host':'worker')
      for(const port of [...row.external,...row.missing,...row.dispatch])
        assert.ok(Object.values(port).every(v=>Number.isSafeInteger(v)&&v>0))
      const sum=(list,key)=>list.reduce((n,r)=>n+(r[key]??0),0)
      assert.equal(sum(row.external,'imports'),roots[i].externalEdges)
      assert.equal(sum(row.missing,'imports')+sum(row.missing,'workers'),roots[i].missing)
      assert.equal(sum(row.dispatch,'sites')+sum(row.missing,'workers'),roots[i].workerSites)
    }
  }else assert.ok(!Object.hasOwn(result,'ports'))
  assert.equal(status,'static')
  assert.match(sha256,/^[0-9a-f]{64}$/)
  assert.deepEqual([executed,accepted,runnable],[false,false,false])
  assert.ok(!Object.hasOwn(result,'closed')&&!Object.hasOwn(result,'script'))
  const dual=Object.hasOwn(request,'host')
  assert.equal(roots.length,counts.workerEntries+(dual?2:1))
  for(const row of [counts,...roots])for(const value of Object.values(row))
    assert.ok(Number.isSafeInteger(value)&&value>=0)
  if(dual){
    for(const root of roots)assert.equal(root.sharedFiles+root.exclusiveFiles,root.count)
    assert.equal(roots.reduce((sum,r)=>sum+r.exclusiveFiles,counts.sharedFiles),
      counts.runtimeFiles)
  }
  return result
}
const deny=(request,args)=>run(request,true,args)
const worker=name=>'new Worker(new URL("./'+name+'.ts",import.meta.url))'

test('single-root proof and fields match the original pinned implementation',()=>{
  const request=proof({
    'a.ts':'import "@/view";'+worker('thread')+';',
    'view.ts':'export {}','thread.ts':'import "./view";',
  },'a.ts',{'@/view':'view.ts'})
  const result=run(request)
  assert.equal(result.sha256,'399258573d62ecd027b8b04e0490e0146f1d580b27a5ca31883d74d598d7cebc')
  assert.ok(!Object.hasOwn(result,'sharedFiles')&&!Object.hasOwn(result,'sceneHostShared'))
  assert.ok(result.roots.every(row=>!Object.hasOwn(row,'exclusiveFiles')))
})

test('two real roots close 59 files, share one worker and count each runtime file once',()=>{
  const files={
    'scene.ts':'import "@/join";import "./sceneOnly";import type {T} from "./types";'+
      worker('mesh')+';'+worker('decor')+';',
    'host.js':'import "~/join";import "./hostOnly";'+worker('mesh')+';',
    'join.ts':'import "./all";import "./absent";import "three";',
    'all.ts':'throw Error("MUST_NOT_RUN");',
    'sceneOnly.ts':'import "./parts/0";',
    'hostOnly.ts':'export const host=true;',
    'types.ts':'export type T=string;',
    'mesh.ts':'import "./all";import "./threadOnly";',
    'decor.ts':'import "./all";import "./threadOnly";import "./hostOnly";',
    'threadOnly.ts':'import "./absent";',
  }
  for(let i=0;i<49;i++)files['parts/'+i+'.ts']=i===48?'export {};':'import "./'+(i+1)+'";'
  const single=proof(files,'scene.ts',{'@/join':'join.ts','~/join':'join.ts'})
  assert.equal(deny(single),'GRAPH_UNUSED')
  const request={...single,host:'host.js'}
  const out=run(request)
  assert.equal(out.count,59)
  assert.equal(out.runtimeFiles,58)
  assert.equal(out.bytes,Object.values(files).reduce((n,text)=>n+Buffer.byteLength(text),0))
  assert.equal(out.typeEdges,1)
  assert.equal(out.workerSites,3)
  assert.equal(out.workerEntries,2)
  assert.equal(out.localEdges,59)
  assert.equal(out.externalEdges,1)
  assert.equal(out.missing,2)
  assert.equal(out.missingTargets,1)
  assert.equal(out.sharedFiles,4)
  assert.equal(out.sceneHostShared,2)
  assert.deepEqual(out.roots.map(r=>[r.count,r.sharedFiles,r.exclusiveFiles,r.workerSites]),
    [[53,2,51,2],[4,3,1,1],[3,2,1,0],[4,3,1,0]])
  const reversed=map=>Object.fromEntries(Object.entries(map).reverse())
  assert.deepEqual(run({...request,files:reversed(files),aliases:reversed(single.aliases),
    sha256:reversed(single.sha256)}),out)
})

test('root identity and order bind even when every count is identical',()=>{
  const files={'a.ts':'import "./b";','b.ts':'import "./c";','c.ts':'import "./a";'}
  const request={...proof(files),host:'b.ts'}
  const {sha256,...counts}=run(request)
  assert.equal(counts.cycles,1)
  assert.equal(counts.sceneHostShared,3)
  assert.deepEqual(counts.roots.map(r=>r.exclusiveFiles),[0,0])
  for(const other of [{entry:'b.ts',host:'a.ts'},{host:'c.ts'}]){
    const {sha256:changed,...rest}=run({...request,...other})
    assert.notEqual(changed,sha256)
    assert.deepEqual(rest,counts)
  }
})

test('only one additional exact local root, all pins and aliases remain mandatory',()=>{
  const files={'scene.ts':'export {};','host.ts':'import "@/ui";','ui.ts':'export {};'}
  const aliases={'@/ui':'ui.ts'}
  const dual=f=>({...proof(f,'scene.ts',aliases),host:'host.ts'})
  const valid=dual(files)
  for(const host of ['scene.ts','../host.ts','host','@/ui','HOST.ts','file:///host.ts',
    null,false,['host.ts'],{name:'host.ts'}])
    assert.equal(deny({...valid,host}),'GRAPH_INPUT')
  for(const extra of [{hosts:['ui.ts']},{entries:['ui.ts']},{workers:['ui.ts']},{execute:true}])
    assert.equal(deny({...valid,...extra}),'GRAPH_INPUT')
  const repeated=JSON.stringify(valid).replace('"host":','"h\\u006fst":"ui.ts","host":')
  assert.equal(deny(repeated),'GRAPH_INPUT')
  assert.equal(deny({...valid,files:{...files,'host.ts':'export {};'}}),'GRAPH_PIN')
  assert.equal(deny(dual({...files,'orphan.ts':'export {};'})),'GRAPH_UNUSED')
  assert.equal(deny(dual({...files,'host.ts':'import("@/ui");'})),'GRAPH_UNUSED')
  for(const alias of [{'@/ui':'../ui.ts'},{'@/../ui':'ui.ts'},{'@/ui':'~/ui'}])
    assert.equal(deny({...valid,aliases:alias}),'GRAPH_ALIAS')
  assert.equal(deny({...valid,aliases:{...aliases,'~/unused':'host.ts'}}),'GRAPH_UNUSED')
  assert.equal(deny(dual({...files,'scene.ts':worker('host')})),'GRAPH_ROOT')
})

test('three roots, two fixed worker sites and six missing host targets',()=>{
  const files={
    'src/Scene.tsx':[
      'import {useFrame as onFrame} from "@react-three/fiber";',
      'import type {Props} from "./models";',
      'import {Node} from "@/node";',
      'import "./chunk/0";',
      ...Array.from({length:6},(_,i)=>'import "../host/private-'+i+'";'),
      worker('mesh')+';'+worker('decoration')+';',
      'export function Scene(p:Props){onFrame(()=>null);return <group><Node/></group>}',
      'throw Error("MUST_NOT_RUN");',
    ].join('\r\n'),
    'src/ui/Node.jsx':'export const Node=()=> <mesh/>;',
    'src/models.ts':'export type Props={position:number};',
    'src/mesh.ts':'import {v} from "./shared";self.onmessage=()=>postMessage(v)',
    'src/decoration.ts':'import "./shared";import * as THREE from "three/webgpu";',
    'src/shared.js':'export const v="不应执行 🧩";',
  }
  for(let i=0;i<53;i++)files['src/chunk/'+i+'.ts']=i===52?'import "../../host/private-0";':
    'import "./'+(i+1)+'";'
  const request=proof(files,'src/Scene.tsx',{'@/node':'src/ui/Node.jsx'})
  const first=run(request)
  assert.deepEqual(first,{
    status:'static',executed:false,accepted:false,runnable:false,sha256:first.sha256,
    count:59,bytes:Object.values(files).reduce((n,text)=>n+Buffer.byteLength(text),0),
    runtimeFiles:58,typeEdges:1,localEdges:56,externalEdges:4,externalSpecifiers:3,
    missing:7,missingTargets:6,outside:0,missingTypes:0,missingTypeTargets:0,dynamic:0,
    jsxSites:3,jsxRuntime:2,unboundJsx:0,frameSites:1,workerSites:2,workerEntries:2,cycles:0,
    roots:[
      {count:55,localEdges:54,externalEdges:3,externalSpecifiers:2,workerSites:2,
        missing:7,missingTargets:6,outside:0},
      {count:2,localEdges:1,externalEdges:0,externalSpecifiers:0,workerSites:0,
        missing:0,missingTargets:0,outside:0},
      {count:2,localEdges:1,externalEdges:1,externalSpecifiers:1,workerSites:0,
        missing:0,missingTargets:0,outside:0},
    ],
  })
  const reversed=Object.fromEntries(Object.entries(files).reverse())
  assert.deepEqual(run(proof(reversed,request.entry,request.aliases)),first)
  files['src/shared.js']+=' '
  assert.notEqual(run(proof(files,request.entry,request.aliases)).sha256,first.sha256)
})

test('cycles count strong components once and aliases bind to exact targets',()=>{
  const files={
    'a.ts':'export * from "./b";import "~/c";import "./d";',
    'b.tsx':'import "./a.js";export * from "./leaf";',
    'leaf/index.ts':'import "../b";',
    'c.ts':'import "./c";',
    'd.ts':'import "./c";',
  }
  const first=run(proof(files,'a.ts',{'~/c':'c.ts'}))
  assert.equal(first.cycles,2)
  assert.equal(first.localEdges,8)
  assert.equal(first.count,5)
  assert.equal(first.missing,0)
  const changed=run(proof(files,'a.ts',{'~/c':'d.ts'}))
  assert.equal(first.cycles,changed.cycles)
  assert.notEqual(first.sha256,changed.sha256)
  assert.notEqual(first.sha256,run(proof(files,'b.tsx',{'~/c':'c.ts'})).sha256)
})

test('JSX intrinsic tags, erased types and lexical callback identity stay distinct',()=>{
  const out=run(one([
    'import type {Typed} from "./absent";',
    'export type {Other} from "./absent";',
    'type Point = import("./other").Point;',
    'import {type Input, useFrame as render} from "@react-three/fiber";',
    'import * as F from "@react-three/fiber";',
    'import {useFrame} from "private-plugin";',
    'function hidden(render,F){render(()=>{});F.useFrame(()=>{});}',
    'function View(){render(()=>{});F.useFrame(t=>t);useFrame(()=>{});',
    'return <><ambientLight/><Typed/><Unknown/><F.Mesh/><group/></>}',
  ].join('\n')))
  assert.equal(out.typeEdges,4)
  assert.equal(out.missingTypes,3)
  assert.equal(out.missingTypeTargets,2)
  assert.equal(out.missing,0)
  assert.equal(out.jsxRuntime,1)
  assert.equal(out.jsxSites,6)
  assert.equal(out.unboundJsx,2)
  assert.equal(out.frameSites,2)
  assert.equal(out.externalEdges,4)
  assert.equal(out.externalSpecifiers,3)
  const effect=run(one('import {type Foo} from "./gone";export const x=1'))
  assert.equal(effect.typeEdges,1)
  assert.equal(effect.missingTypes,1)
  assert.equal(effect.missing,1)
  const ambient=run(one('declare const Gone:any;export const View=()=> <Gone />;'))
  assert.equal(ambient.unboundJsx,1)
})

test('dynamic or shadowed worker sites cannot bind',()=>{
  const result=run(proof({
    'entry.ts':[
      worker('thread')+';'+worker('thread')+';',
      worker('missing')+';',
      'function local(Worker){return '+worker('thread')+'}',
      'function localURL(URL){return '+worker('thread')+'}',
      'new Worker(new URL("./thread.ts",import.meta.url),{type:"module"});',
      'new Worker(new URL(path,import.meta.url));',
      'const a=import("./thread.ts");require("private");',
      '// '+worker('ignored'),
      'const text="useFrame(foo)";',
    ].join('\n'),
    'thread.ts':'self.onmessage=e=>self.postMessage(e.data)',
  }))
  assert.equal(result.workerSites,3)
  assert.equal(result.workerEntries,1)
  assert.equal(result.dynamic,6)
  assert.equal(result.frameSites,0)
  assert.equal(result.missing,1)
  assert.equal(result.roots[0].count,1)
  assert.equal(result.roots[1].count,1)
  assert.equal(result.cycles,0)
})

test('missing and outside spellings never trigger a disk lookup',()=>{
  const request=one('import "../helmet-scene-graph.mjs";import "../helmet-scene-graph.mjs";'+
    'import "@/private";import "./private";import "./folder/../private";')
  const result=run(request)
  assert.equal(result.count,1)
  assert.equal(result.missing,5)
  assert.equal(result.missingTargets,3)
  assert.equal(result.outside,2)
  assert.equal(result.externalEdges,0)
  assert.equal(result.localEdges,0)
})

test('reject malformed input, ambiguous paths and disconnected files without diagnostics',()=>{
  const p=one('export const x=1')
  const raw=JSON.stringify(p)
  for(const input of [
    raw.replace('"entry":','"entr\\u0079":"private","entry":'),
    raw.replace('"files":{','"files":{"private-scene.tsx":"first",'),
    raw.replace('"sha256":{','"sha256":{"private-scene.tsx":"first",'),
    raw.replace('"aliases":{}','"aliases":{"@/q":"x","@/q":"x"}'),
    Buffer.from([0xff,0xfd,0x00]),{...p,execute:true},{...p,files:[]},
    {...p,entry:'other.tsx'},{...p,sha256:{}},{...p,sha256:{[p.entry]:'0'.repeat(64)}},
    {...p,files:{[p.entry]:p.files[p.entry]+' '}},one('const x="\ud800";'),
    proof({'../private.ts':'export const x=1'}),proof({'private.d.ts':'declare const x:number'}),
    proof({'private.jsx':'const x=1','Private.jsx':'const y=2'}),
    proof({'node_modules/private.js':'throw 0;'}),
    proof({'private.ts':'import "./leaf"','leaf.ts':'throw 1;','leaf.tsx':'throw 2;'}),
    proof({'private.ts':'import("./lazy")','lazy.js':'throw 0;'}),
    {...p,aliases:{react:p.entry}},{...p,aliases:{'@/*':p.entry}},
    {...p,aliases:{'@/unused':p.entry}},{...p,aliases:{'@/q':'absent.js'}},
    one('import "https://private.invalid/x"'),one('import "node:fs"'),
    one('import "./private%2fts"'),one('import "./private\\x2ets"'),
    one('export const broken=<Unknown>'),one('/// <reference path="x.ts" />\nexport {}'),
    one('/** @jsxImportSource private */\nexport const e=<mesh/>'),
  ])deny(input)
  deny(p,['--pipe'])
  const oversized=proof(Object.fromEntries(
    Array.from({length:129},(_,n)=>[n+'.ts','export const value=1'])))
  assert.equal(deny(oversized),'GRAPH_LIMIT')
})


const option=['--ports-proof']
const inspect=request=>run(request,false,option)

test('ports retain both original proofs and partition gaps, type edges and thread dispatch',()=>{
  const files={
    'scene.ts':'import "@/common";import "./gap";import type {T} from "./types";'+
      worker('mesh')+';'+worker('mesh')+';'+worker('garden')+';',
    'host.ts':'import "./common";import "./host-a";import "./host-b";'+
      'import "./host-c";import "./host-d";'+worker('mesh')+';',
    'common.ts':'import "./folder/../shared-gap";import type {A} from "./missing-type";',
    'types.ts':'export type {B} from "./other-type";',
    'mesh.ts':'import "./parts/0";',
    'garden.ts':'import "./parts/0";import * as M from "three/webgpu";new M.Color();',
  }
  for(let i=0;i<53;i++)files['parts/'+i+'.ts']=i===52?'throw Error("MUST_NOT_RUN");':
    'import "./'+(i+1)+'";'
  const request={...proof(files,'scene.ts',{'@/common':'common.ts'}),host:'host.ts'}
  const {ports,...prior}=inspect(request)
  assert.deepEqual(prior,run(request))
  assert.equal(prior.count,59)
  assert.equal(prior.missingTargets,6)
  assert.equal(prior.missingTypeTargets,2)
  const [scene,host,mesh,garden]=ports.roots
  assert.deepEqual(scene.dispatch,[{root:2,sites:2},{root:3,sites:1}])
  assert.deepEqual(host.dispatch,[{root:2,sites:1}])
  assert.deepEqual([mesh.dispatch,garden.dispatch],[[],[]])
  const ids=(root,key)=>root.missing.filter(r=>r[key]).map(r=>r.id)
  const overlap=(a,b)=>a.filter(id=>b.includes(id))
  const sceneGaps=ids(scene,'imports'),hostGaps=ids(host,'imports')
  const sceneTypes=ids(scene,'types'),hostTypes=ids(host,'types')
  assert.deepEqual([sceneGaps.length,hostGaps.length,overlap(sceneGaps,hostGaps).length],[2,5,1])
  assert.deepEqual([sceneTypes.length,hostTypes.length,overlap(sceneTypes,hostTypes).length],[2,1,1])
  assert.deepEqual([scene.typeFiles,host.typeFiles,scene.typeEdges,host.typeEdges],[1,0,3,1])
  assert.deepEqual([scene.external,host.external,mesh.external,mesh.missing,garden.missing],
    [[],[],[],[],[]])
  assert.equal(garden.external.length,1)
  assert.equal(garden.external[0].constructs,1)
  const reversed=map=>Object.fromEntries(Object.entries(map).reverse())
  assert.deepEqual(inspect({...request,files:reversed(files),sha256:reversed(request.sha256)}).ports,
    ports)
  const single=one('export const x=1')
  const {ports:extra,...legacy}=inspect(single)
  assert.deepEqual(legacy,run(single))
  assert.notEqual(inspect(one('export const x=1 ')).ports.sha256,extra.sha256)
})

test('ports identify actual lexical uses, automatic JSX and indirect operations without names',()=>{
  const out=inspect(one([
    'import View,{Widget as Child,type Props} from "./private";',
    'import * as Space from "three";',
    'import {useFrame as tick} from "@react-three/fiber";',
    'function tucked(View,Child,Space,tick){',
    'View();new Child();Space.go();tick(()=>{});return <Space.Tile/>}',
    'const event={View:1}; type Shape=typeof View; event.View;',
    'new View(); new Space.Box(); Space.method(); Child(); tick(()=>null);',
    'const v=<><View/><Child/><Space.Tile/><mesh/></>;',
    'const indirect=Child; Space[key]();export {View as Other};',
  ].join('\n')))
  const [root]=out.ports.roots
  assert.equal(root.frameSites,1)
  assert.equal(root.unboundJsx,0)
  const {id,...local}=root.missing[0]
  assert.deepEqual(local,{imports:1,defaults:1,named:1,types:1,constructs:1,calls:1,
    components:2,reexports:1,opaque:2})
  const module=root.external.find(r=>r.namespaces)
  assert.notEqual(id,module.id)
  assert.deepEqual(module,{id:module.id,imports:1,namespaces:1,constructs:1,methods:1,
    components:1,opaque:1})
  const automatic=root.external.find(r=>r.automatic)
  assert.equal(automatic.calls,6)
  assert.equal(automatic.automatic,1)
  assert.equal(root.external.find(r=>r!==automatic&&r!==module).calls,1)
})

test('manual JSX helpers stay distinct, repeated imports count uses once and forwarding is opaque',()=>{
  const [root]=inspect(one([
    'import {jsx as manual} from "react/jsx-runtime";',
    'import {A} from "./private";import {A as B} from "./private";',
    'const element=<A/>;manual(A,{});B();A();',
    'const indirect={B}; B?.(); A(...args);',
    'export * from "./private";',
  ].join('\n'))).ports.roots
  const [gap]=root.missing,[runtime]=root.external
  assert.deepEqual(gap,{id:gap.id,imports:3,named:2,components:1,calls:2,reexports:1,opaque:5})
  assert.deepEqual(runtime,{id:runtime.id,imports:2,named:2,calls:2,automatic:1})
  const manual=inspect(one('import {jsx as draw} from "react/jsx-runtime";draw("mesh",{})'))
  assert.equal(manual.ports.roots[0].external[0].automatic,undefined)
  const fallback=inspect(one('import X from "./private";const x=<X {...p} key="k"/>'))
  assert.equal(fallback.ports.roots[0].external[0].automatic,1)
  assert.equal(fallback.ports.roots[0].missing[0].components,1)
})

test('type reach cannot schedule a thread or attribute calls to a runtime root',()=>{
  const files={
    'a.ts':'import type {A} from "./types";import {type B} from "./shared";'+
      'import type {Thing} from "private";type T=import("./private").Thing;',
    'b.ts':'import "./types";import "./private";',
    'types.ts':'import {go} from "private";go();'+worker('thread')+';',
    'thread.ts':'self.onmessage=()=>{};',
  }
  const [a,b]=inspect({...proof(files),host:'b.ts'}).ports.roots
  assert.deepEqual(a.dispatch,[])
  assert.deepEqual(b.dispatch,[{root:2,sites:1}])
  const [ref]=a.external
  assert.deepEqual(ref,{id:ref.id,types:1,viaTypes:1})
  assert.deepEqual(b.external,[{id:ref.id,imports:1,named:1,calls:1}])
  const local=a.missing.find(r=>!r.imports)
  assert.notEqual(local.id,ref.id)
  assert.equal(local.id,b.missing[0].id)
  assert.equal(local.types,1)
  const mixed=a.missing.find(r=>r.imports)
  assert.deepEqual(mixed,{id:mixed.id,imports:1,types:1,sideEffects:1})
})

test('unresolved and shadowed workers remain gaps, only fixed constructors dispatch',()=>{
  const request=proof({
    'scene.ts':worker('thread')+';'+worker('private')+';'+
      'function hidden(Worker){return '+worker('thread')+'}'+
      'new SharedWorker(name);import(path);',
    'thread.ts':'import "./private.ts";',
  })
  const [scene,thread]=inspect(request).ports.roots
  assert.deepEqual(scene.dispatch,[{root:1,sites:1}])
  assert.equal(scene.dynamicWorkers,2)
  assert.equal(scene.dynamic,3)
  assert.equal(scene.missing[0].workers,1)
  assert.equal(scene.missing[0].id,thread.missing[0].id)
  assert.equal(thread.missing[0].imports,1)
  assert.equal(thread.dynamicWorkers,0)
})

test('ports refuse new input fields, stale pins, invalid graph options or ambiguous references',()=>{
  const request=one('throw Error("MUST_NOT_RUN")')
  assert.equal(deny({...request,ports:{}},option),'GRAPH_INPUT')
  assert.equal(deny({...request,library:{}},option),'GRAPH_INPUT')
  assert.equal(deny({...request,files:{[request.entry]:'throw 0'}},option),'GRAPH_PIN')
  assert.equal(deny(request,[...option,'--pipe']),'GRAPH_INPUT')
  assert.equal(deny(request,[...option,...option]),'GRAPH_INPUT')
  assert.equal(deny(proof({'a.ts':'import "./b"','b.ts':'throw 0','b.tsx':'throw 1'}),option),
    'GRAPH_AMBIGUOUS')
})
