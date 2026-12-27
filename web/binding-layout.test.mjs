// All fixtures are in-memory fragments passed to the real isolated TS checker.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {NODE,SANDBOX,TYPESCRIPT,verifyBodyLayout} from './project-semantic.mjs'

const sandbox={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE,TYPESCRIPT].every(p=>existsSync(p))}
const base='const item = new Lib.Widget({enabled:true, color:Lib.BLUE})'
const next='const item = new Lib.Panel({enabled:true, color:Lib.RED})'
const header='function host(Lib:any){\n'
const tail='\n  consume(item)\n}\n'
function layout(body,{original=base,front=header,end=tail,params='Lib:any'}={}){
  const first=front.split('\n').length
  return [`export function run(${params}):void {\n${body}\n}\n`,
    front+original+end,front+body+end,2,1+body.split('\n').length,
    first,first+original.split('\n').length-1]
}
test('body preserves a local constructor binding on baseline and same-namespace replacements',sandbox,async()=>{
  assert.equal(await verifyBodyLayout(layout(base)),true)
  assert.equal(await verifyBodyLayout(layout(next.replace('{enabled','{\n  enabled'))),true)
  const nested=body=>body.replace('Lib.','Lib.ui.').replace('color:Lib.BLUE','theme, offsets:[1,-2]')
    .replace('color:Lib.RED','theme, offsets:[1,2]')
  assert.equal(await verifyBodyLayout(layout(nested(next),{original:nested(base),params:'Lib:any, theme:string'})),true)
  for(const body of [
    'void 0',next.replace('item','other'),next.replace('const','let'),next.replace('const','var'),
    '{ '+next+' }','const item = null','const item = undefined','const item = {}',
    next.replace('Lib.Panel','Other.Panel'),next.replace('Lib.Panel','Lib.sub.Panel'),
    next.replace('Lib.Panel','Lib[key]'),next.replace('Lib.Panel','Lib.constructor'),
    next.replace('Lib.Panel','Lib'),'declare '+next,
    next.replace('enabled:true','enabled:false'),next.replace('enabled:true,',''),
  ])assert.equal(await verifyBodyLayout(layout(body)),false,body)
})
test('constructor replacement is a single declaration with a data-only object',sandbox,async()=>{
  for(const body of [
    next+'\nleak(item)',next+', extra = leak(item)',next+'\nconst item=0',
    ...['tick()','n++','(cache=item)','new Lib.Nested()','[...parts]','()=>item','fresh','Other.BLUE',
      'Lib[tick()]','{get x(){return 0}}','{__proto__:item}'].map(v=>next.replace('Lib.RED',v)),
    next.replace('color:Lib.RED','...other'),next.replace('color:Lib.RED','[key]:1'),
    next.replace('color:Lib.RED','enabled:false')
  ])assert.equal(await verifyBodyLayout(layout(body)),false,body)
})
test('conflicting bindings fail on the baseline, in the wrapper, and after replacement',sandbox,async()=>{
  for(const opts of [
    {front:header+'let item=1\n'},{end:'\nconst item=1'+tail},
    {front:'function host(Lib:any,item:any){\n'},{params:'Lib:any,item:any'},
    {original:base.replace('Lib.BLUE','tick()')}
  ])assert.equal(await verifyBodyLayout(layout(next,opts)),false)
  assert.equal(await verifyBodyLayout(layout('const temp=1',{original:'use()',front:header+'let temp=0\n'})),false)
})
test('ordinary statements retain referenced names, not unrelated property names or nested locals',sandbox,async()=>{
  const original='const item=1'
  assert.equal(await verifyBodyLayout(layout('const item=2',{original})),true)
  for(const body of ['void 0','const other=2','{const item=2}','let item=2','const item=null']){
    assert.equal(await verifyBodyLayout(layout(body,{original,end:'\n  later(()=>({item}))\n}\n'})),false,body)
  }
  assert.equal(await verifyBodyLayout(layout('run()',{original,
    end:'\n  use(row.item, {item:1})\n  later((item:number)=>item)\n}\n'})),true)
  assert.equal(await verifyBodyLayout(layout('function add(x:number){return x+1}\nrow.n=add(row.n)',
    {original:'row.n--',end:'\n}\n'})),true)
})
