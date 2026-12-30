// Deterministic synthetic project. No runtime source or library from a card.
import assert from 'node:assert/strict'
import test from 'node:test'
import {createHash} from 'node:crypto'
import {runInNewContext} from 'node:vm'
import {walkFixture} from './helmet-walk-source.test.mjs'
import {walkSource} from './helmet-walk-source.mjs'
import {sceneInventory} from './helmet-scene-graph.mjs'
import {buildStride} from './helmet-walk-link.mjs'

const sha=text=>createHash('sha256').update(text).digest('hex')
const contents='throw Error("NEVER_LOAD");\nexport const sky={y:3};\n'+
  'export function unused(){fetch("never")}\nconst d:number=2;\n'+
  'export function boost(n:number){return Math.min(n,d)}'
export function strideFixture(change=(x=>x),component=(x=>x),edit){
  const {height,bindings,ranges}=walkFixture(edit)
  const {entry:host,files:history}=height.host.original
  const file=height.name
  height.caller=height.caller.replace('import {useFrame,sky} from "absent";',
    'import {useFrame} from "@react-three/fiber";\n'+
    'import {look as sky,boost} from "./via";\n'+
    'import {more} from "synthetic-library";\n'+
    'const safe=()=>boost(more());')
  height.caller=component(height.caller)
  height.sha256=sha(height.caller)
  const files={[file]:height.caller,...history,'src/via.ts':'export {sky as look,boost} from "./unit";',
    'src/unit.ts':change(contents)}
  const graph={entry:file,host,files,aliases:{},
    sha256:Object.fromEntries(Object.entries(files).map(([name,text])=>[name,sha(text)]))}
  const walk=walkSource(height,bindings,ranges)
  const {record}=sceneInventory(graph)
  const proofs=[walk.proof,record.sha256,record.ports.sha256]
  return {height,bindings,ranges,graph,proofs,ports:[]}
}

if(import.meta.main){
  const fail=(f,code)=>assert.throws(()=>buildStride(f),{message:'STRIDE_'+code})
  test('two real slices retain original timing and only required module statements',()=>{
    const src=strideFixture()
    const [a,b]=buildStride(src)
    assert.deepEqual(buildStride(JSON.parse(JSON.stringify(src))),[a,b])
    assert.deepEqual([a.summary.modules,b.summary.modules],[1,2])
    assert.deepEqual([a.summary.count,b.summary.count],[29,43])
    assert.equal(b.summary.redirects,2)
    assert.equal(b.summary.packages,1)
    assert.doesNotMatch(b.js,/NEVER_LOAD|unused|fetch|useFrame|import |export |<aside/)
    const ran=[]
    const camera={y:0},player={pos:{x:1,y:1,z:0}}
    const world={grid:{query:(...arg)=>{ran.push(arg);return 1}},
      update:v=>{assert.equal(v.point,player);ran.push('update')}}
    // Evaluate only this synthetic fixture, never the incoming project graph.
    const fn=runInNewContext(b.js,Object.create(null),{timeout:200})
    const step=fn(b.inputs.map(([,kind])=>({world,host:player,package:()=>3})[kind]))
    step({camera},0.5)
    assert.deepEqual(ran,[[1,0.5,0,0,-1,0,3.5],'update'])
    assert.deepEqual(player.pos,{x:2,y:0.5,z:0.5})
    assert.equal(camera.y,5)
    assert.equal(b.summary.sha256,sha(b.js))
    assert.doesNotMatch(JSON.stringify(b.summary),/unit.ts|synthetic-library|boost|point/)
  })
  test('the independent graph, ports and walk proofs must all match',()=>{
    const f=strideFixture()
    for(const index of [0,1,2]){
      const proofs=f.proofs.slice()
      proofs[index]=sha('different')
      fail({...f,proofs},index===0?'PROOF':'GRAPH')
    }
    for(const ports of [[0],[1],[99],[3,3],[true],[3.5]])fail({...f,ports},'PORTS')
    f.graph.files['src/unit.ts']+=' '
    fail(f,'INPUT')
  })
  test('anonymous bridge slots omit a designated declaration without erasing unrelated code',()=>{
    const f=strideFixture()
    const [a,b]=buildStride({...f,ports:[5]})
    assert.equal(a.summary.bridge,0)
    assert.equal(b.summary.bridge,1)
    assert.equal(b.summary.packages,0)
    assert.doesNotMatch(b.js,/boost|more/)
    assert.match(b.js,/sky/)
  })
  test('component-local motion functions keep their own bindings and do not mount the app',()=>{
    const fixture=strideFixture(undefined,s=>s.replace('const safe=()=>boost(more());',
      'const scale=5; const gain=()=>scale;').replace('useFrame((',
        'const scale=2; const rise=(n:number)=>n+scale; const safe=()=>gain()+rise(point.pos.x);'+
        'throw Error("NO_MOUNT");useFrame(('))
    const [a,b]=buildStride(fixture)
    assert.doesNotMatch(a.js,/NO_MOUNT|gain|rise/)
    assert.doesNotMatch(b.js,/NO_MOUNT|boost|more/)
    assert.match(b.js,/gain/)
    const camera={y:0},player={pos:{x:1,y:1,z:0}}
    const world={grid:{query:()=>1},update(){}}
    const run=runInNewContext(b.js,Object.create(null),{timeout:200})
    run(b.inputs.map(([,kind])=>({world,host:player})[kind]))({camera},0.5)
    assert.equal(camera.y,12)
    const bridged=buildStride({...fixture,ports:[5]})[1]
    assert.equal(bridged.summary.host,2)
    assert.doesNotMatch(bridged.js,/gain|rise/)
  })
  test('world destructured from a component is kept separate from the original module',()=>{
    const f=strideFixture(undefined,s=>s.replace('tick(w:World,','tick(host:World,')
      .replace('useFrame((', 'const {w}=host;useFrame(('))
    assert.deepEqual(buildStride(f).map(x=>x.summary.world),[1,1])
  })
  test('unsupported nested module input cannot silently become a host slot',()=>{
    const f=strideFixture(undefined,s=>s.replace('const safe=()=>boost(more());','')
      .replace('useFrame((', 'let value:number;const safe=()=>value;useFrame(('))
    fail(f,'VARIABLE')
  })
  test('the first slice may depend indirectly on an import named later by the camera',()=>{
    const f=strideFixture(undefined,s=>s.replace('point:Point','unusedPoint:Point')
      .replace('useFrame((', 'const point={pos:{x:sky.y,y:1,z:0}};useFrame(('))
    const [a,b]=buildStride({...f,ports:[4]})
    assert.deepEqual([a.summary.bridge,b.summary.bridge],[1,1])
    assert.deepEqual([a.summary.redirects,b.summary.redirects],[1,2])
    assert.equal(a.summary.host,0)
    assert.equal(a.summary.modules,1)
    assert.equal(b.summary.modules,2)
    let pos
    const world={grid:{query:()=>1},update:item=>{pos=item.point.pos}}
    const run=runInNewContext(a.js,Object.create(null),{timeout:200})
    run(a.inputs.map(([,kind])=>({world,bridge:{y:3}})[kind]))({},0.5)
    assert.deepEqual({...pos},{x:6,y:.5,z:1.5})
  })
  test('misleading declarations, dynamic imports and undeclared replacements do not link',()=>{
    fail(strideFixture(s=>s.replace('export const sky','const sky')),'REEXPORT')
    fail(strideFixture(s=>s.replace('Math.min(n,d)','fetch(n)')),'DYNAMIC')
    fail(strideFixture(s=>s.replace('Math.min(n,d)','import("nowhere")')),'DYNAMIC')
  })
  test('a bridge owns the same declaration through a barrel, a direct import and a local use',()=>{
    const f=strideFixture(
      s=>s.replace('sky={y:3}', 'sky={y:unexpected()}').replace('Math.min(n,d)','sky.y+d+n'),
      s=>s.replace('const safe=()=>boost(more());',
        'import {sky as another} from "./unit";const safe=()=>boost(another.y);'))
    const b=buildStride({...f,ports:[4]})[1]
    assert.equal(b.summary.bridge,1)
    assert.doesNotMatch(b.js,/unexpected/)
    const camera={y:0},player={pos:{x:1,y:1,z:0}}
    const world={grid:{query:()=>1},update(){}}
    const run=runInNewContext(b.js,Object.create(null),{timeout:200})
    run(b.inputs.map(([,kind])=>({world,host:player,bridge:{y:4}})[kind]))({camera},0.5)
    assert.equal(camera.y,14)
  })
  test('reject a live export reassigned by the retained code, allow changes to its fields',()=>{
    const moved=strideFixture(s=>s.replace('const sky','let sky')
      .replace('return Math.min(n,d)','sky={y:n};return Math.min(n,d)'))
    fail(moved,'LIVE_BINDING')
    buildStride(strideFixture(s=>s.replace('return Math.min(n,d)',
      'sky.y=n;return Math.min(n,d)')))
  })
  test('an explicit component input can be reached indirectly before its first direct use',()=>{
    const f=strideFixture(undefined,s=>s.replace('point:Point','unusedPoint:Point')
      .replace('const safe=()=>boost(more());','')
      .replace('useFrame((', 'const safe=()=>3;const point={pos:{x:safe(),y:1,z:0}};useFrame(('))
    const [a,b]=buildStride({...f,ports:[5]})
    assert.equal(a.summary.host,1)
    assert.equal(b.summary.host,1)
    assert.doesNotMatch(a.js,/=> 3/)
  })
}
