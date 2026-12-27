import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {importsTarget} from './local-import-edges.mjs'
import {NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'

const isolated={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE,TYPESCRIPT].every(file=>existsSync(file))}
const src='src/pages/main.tsx',target='src/table.ts'

test('exact top-level imports and re-exports resolve only inside the approved source tree',isolated,async()=>{
  for(const [from,code,to] of [
    [src,"import { x } from '../table'; export default <p>{x}</p>",target],
    [src,"export {x} from '../table.ts'; throw Error('never execute')",target],
    ['src/panel.js',"import './view.js'",'src/view.js'],
    ['src/screen.ts',"export * from './detail'",'src/detail/index.ts'],
    ['opencard/src/pages/card.tsx',"import Header from '../Header'; const x=<Header/>",'opencard/src/Header.tsx'],
    ['opencard/src/index.js',"const table = require('./table.json')",'opencard/src/table.json'],
    ['src/u.ts',"import table from './table.json'",'src/table.json'],
    ['src/u.ts',"import table = require('./table.json')",'src/table.json'],
  ])assert.equal(await importsTarget(from,Buffer.from(code),to,undefined,[from,to,'other/file.js']),true,code)
})

test('strings, comments, type-only edges, computed loaders and shadowed require are not static edges',isolated,async()=>{
  const code=[
    "// import c from '../table.ts'",
    "/* export * from '../table' */",
    "const fake=\"require('../table')\";",
    "import type { A } from '../table'",
    "export {type A} from '../table'",
    "import {type B} from '../table'",
    "const view=<div>import '../table'</div>",
    "const lazy=import('../table')",
    "const call=require('../ta'+'ble')",
    "const template=require(\x60../table\x60)",
    "obj.require('../table')",
    "require?.('../table')",
    "require('../table', 1)",
  ].join('\n')
  assert.equal(await importsTarget(src,code,target),false)
  assert.equal(await importsTarget(src,"const require=()=>0;const x=require('../table')",target),false)
  assert.equal(await importsTarget(src,"function f(require){return require('../table')}",target),false)
  assert.equal(await importsTarget(src,"import '../table';const x=;",target),false)
})

test('no basename guessing, encoded separators, implicit JSON or escaping and re-entering the root',isolated,async()=>{
  const code=['table','../table.ts.bak','../tableX','../Table','/src/table.ts','../table.ts?q',
    '../table#x','../%74able','..\\x2ftable','../../src/table','../skip/../table',
    'file:///src/table.ts'].map(path=>"import '"+path+"'").join('\n')
  assert.equal(await importsTarget(src,code,target),false)
  assert.equal(await importsTarget(src,"const table=require('../table')",'src/table.json'),false)
  assert.equal(await importsTarget('opencard/src/a.ts',"import '../src/b'",'opencard/src/b.ts'),false)
})

test('ambiguous paths in the supplied tree fail closed without guessing an extension or index',isolated,async()=>{
  for(const other of ['src/table.js','src/table/index.ts','src/table.json','src/table/package.json']){
    assert.equal(await importsTarget(src,"import '../table'",target,undefined,[target,other,src]),false,other)
  }
  assert.equal(await importsTarget(src,"import '../table.ts'",target,undefined,[target,'src/table.js',src]),true)
})

test('cross-root, unbound, malformed, oversized or cancelled input cannot establish an edge',async()=>{
  for(const [from,to] of [[src,'opencard/src/table.ts'],['opencard/src/view.ts','opencard/table.ts'],
    ['../src/view.js',target],['/src/view.js',target],[src,'src/../src/table.ts'],[src,'src/node_modules/table.ts'],
    ['src/view.css',target],['src/view.d.ts',target],[src,src],[src,'src/table.d.ts']]){
    assert.equal(await importsTarget(from,"import '../table'",to),false)
  }
  for(const paths of [[src],[target],[src,target,'src/TABLE.ts'],null]){
    assert.equal(await importsTarget(src,"import '../table'",target,undefined,paths),false)
  }
  for(const data of [null,Buffer.from([255]),'x'.repeat(2*1024*1024+1),'\0']){
    assert.equal(await importsTarget(src,data,target),false)
  }
  assert.equal(await importsTarget(src,"import '../table'",target,AbortSignal.abort()),false)
})
