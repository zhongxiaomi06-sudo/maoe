import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {checkTypes,NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'

const isolated={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE,TYPESCRIPT].every(file=>existsSync(file))}

test('controlled compilation emits each TS source in memory without executing it or reading tsconfig',isolated,async()=>{
  const result=await checkTypes({
    'tsconfig.json':'{"extends":"./absent","compilerOptions":{"plugins":[{"name":"bad"}]}}',
    'src/math.ts':'export const twice=(n:number)=>n*2;throw Error("must not run")',
    'src/data.ts':'export const xs:number[]=[1,2,3]',
    'src/panel.tsx':"import {twice} from './math';import {xs} from './data.js';export const ys:number[]=xs.map(twice)",
    'sibling.mts':"import {twice} from './src/math.ts';export const v:number=twice(1)",
    'frozen.test.mjs':"import test from 'node:test'",
  })
  assert.equal(result.ok,true,result.report)
  assert.equal(result.emitted,true)
  assert.match(result.report,/编译 4 个.*未执行框架构建/)
})

test('type errors prevent emission and disclose no model output or filenames',isolated,async()=>{
  const result=await checkTypes({
    'marker.ts':"export const name = 'DO_NOT_LEAK'",
    'broken.ts':"import {name} from './marker';export const count:number=name",
  })
  assert.equal(result.ok,false)
  assert.equal(result.emitted,false)
  assert.equal(result.blocked,false)
  assert.match(result.report,/TS2322/)
  assert.doesNotMatch(result.report,/marker|broken|DO_NOT_LEAK|maoe-semantic/)
})

test('JSX without its type declarations blocks rather than guessing a framework',isolated,async()=>{
  const panel={'Panel.tsx':'export const Label = () => <span />'}
  const absent=await checkTypes(panel)
  assert.equal(absent.ok,false)
  assert.equal(absent.blocked,true)
  assert.match(absent.report,/缺少依赖.*7026/)
  const provided=await checkTypes({...panel,
    'jsx.d.ts':'declare namespace JSX { interface IntrinsicElements { span: {} } }'})
  assert.equal(provided.ok,true,provided.report)
  assert.equal(provided.emitted,true)
})

test('missing relative, bare and side-effect dependencies block instead of inviting repairs',isolated,async()=>{
  for(const source of ["import './absent'","import 'typescript'","import '../outside'",
      "const name:string='x';export const mod=import(name)","const missing=require('./missing')"]){
    const result=await checkTypes({'entry.ts':source})
    assert.equal(result.ok,false)
    assert.equal(result.emitted,false)
    assert.equal(result.blocked,true)
    assert.match(result.report,/缺少依赖.*2307/)
    assert.doesNotMatch(result.report,/absent|outside|entry/)
  }
})

test('empty, out-of-scope, suppressed or cancelled requests never claim compilation',async()=>{
  for(const files of [{},{'file.js':'const x=1'},{'../file.ts':'export const x=1'},
    {'/absolute.ts':'const a=1'},{'x.ts':'// @ts-nocheck\nconst a:number="wrong"'},
    {'a.ts':'','A.ts':''},{'ambient.d.ts':'declare const n:number'}]){
    const result=await checkTypes(files)
    assert.equal(result.ok,false)
    assert.equal(result.blocked,true)
    assert.equal(result.emitted,false)
  }
  const cancelled=await checkTypes({'x.ts':'export const y=1'},AbortSignal.abort())
  assert.equal(cancelled.ok,false)
  assert.equal(cancelled.blocked,true)
  assert.equal(cancelled.hostInterrupted,true)
  assert.match(cancelled.report,/取消/)
})
