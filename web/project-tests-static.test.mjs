// Disposable sources only. The compiler parses TSX without linking or evaluating
// an import. GitHub authorization is replaced for the contract tests.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {mkdir,mkdtemp,realpath,rm,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {checkCSS} from './project-css.mjs'
import {moduleTarget,runChecks} from './project-tests.mjs'
import {contract} from './engineering-contract.mjs'
import {ensureProjectGit} from './git-policy.mjs'
import {directory} from './lab-entry.mjs'
import {clean} from './project-files.mjs'

const isolated = {skip:process.platform!=='darwin'||process.arch!=='arm64'||
  !existsSync('/usr/bin/sandbox-exec')||
  !existsSync(new URL('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node',import.meta.url))}
async function fixture(t) {
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-static-fixture-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  return {dir,put:(name,data)=>writeFile(join(dir,name),data,{mode:0o600})}
}

test('CSS keeps quoted delimiters, escaped selectors, comments, functions, grouping and keyframes separate',()=>{
  for (const text of [
    '.box { --brand: #ddd; /* } */ color: var(--brand, rgb(1 2 3 / 40%)) }',
    '@layer reset, app; @media (width > 10px) { .box[data-x=";"]::after { content: "} \\" {" } }',
    '@keyframes fade { 0%, 15% { opacity: 0 } to { opacity: 1 } }',
    '.a\\:b { background: url(data:image/png;base64,c2FtcGxl); &:focus { outline: none } }',
    '@font-face { font-family: "Demo"; src: local("Demo") }',
    '.box { @media (hover:hover) { transform: scale(1.05) } }',
  ]) assert.equal(checkCSS(text),undefined)
})

test('CSS catches structural errors with positions and diagnostics omit the source',()=>{
  for (const text of [
    'body { color: red', 'body { color: red }}', 'body { content: "broken }',
    '/* never closed', '.a { color: red; /* ; }', 'x { color: var(--x] }',
    '.a {color red}', 'x { color:; }', '.a { padding: 1px margin: 2px; }',
    '.a { width: calc(1px }', 'color: red;', '@media screen { color: red }',
    'body {} garbage', '{color:red}', '/* only comments */', '.b{} */',
    '.x { width: '+'('.repeat(257)+'1'+')'.repeat(257)+'; }',
  ]) assert.match(checkCSS(text),/^CSS \d+:\d+ /,text)
  const error=checkCSS('.item {\n  source_marker invalid\n}')
  assert.match(error,/CSS 2:3 /)
  assert.doesNotMatch(error,/source_marker/)
})

test('design annotations do not whitelist credential values, neighbors or personal content',()=>{
  const good='type Theme = {colorToken: string}; const theme = {colorToken: swatches[row.id].paint, }'
  assert.equal(clean(good),true)
  assert.equal(clean('.panel { --brand-color: #aabbcc; color: var(--brand-color) }'),true)
  for (const bad of [
    'const obj = { colorToken: "DEMO" }', 'const obj = { colorToken: \x60DEMO\x60 }',
    'const obj = { colorToken: swatches[row.id].paint, password: "DEMO" }',
    '.panel { --access-token: DEMO; }', 'const data = { apiKey: "DEMO" }',
    'const note = "demo@example.invalid"', 'const val = "Bearer DEMO"',
    'const data = { colorToken: "swatches[row.id].paint" }',
  ]) assert.equal(clean(good+'\n'+bad),false)
})

test('TSX parses in isolation, avoids import resolution and never counts as an executable test target',isolated,async t=>{
  const {dir,put}=await fixture(t)
  assert.equal(moduleTarget('Panel.tsx'),false)
  assert.equal(moduleTarget('theme.css'),false)
  await put('Panel.tsx','import { Missing } from "./never-installed"\n'+
    'const label: number = "unchecked"; throw Error("not evaluated")\n'+
    'export default () => <Missing>{label}</Missing>')
  const ok=await runChecks(dir,['Panel.tsx'])
  assert.equal(ok.ok,true,ok.output)
  assert.match(ok.staticReport,/TSX.*未检查类型.*框架构建.*视觉/)
  assert.match(ok.output,/没有运行 node:test/)
  await put('Panel.tsx','export const Panel = () => (\n  <source_marker></div>\n)')
  const bad=await runChecks(dir,['Panel.tsx'])
  assert.equal(bad.ok,false)
  assert.match(bad.output,/Panel\.tsx TSX.*\nTSXError: 2:\d+ TS\d+/)
  assert.doesNotMatch(bad.output,/source_marker|maoe-tsx-/)
})

test('a CSS or TSX failure gates functional tests, TSX and parser stay outside their workspace',isolated,async t=>{
  const {dir,put}=await fixture(t)
  const paths=['panel.css','Panel.tsx','calc.mjs','calc.test.mjs']
  const options={classify:true,collectNames:true,targets:paths.slice(0,-1)}
  await put('calc.test.mjs',"import test from 'node:test'; import assert from 'node:assert/strict';"+
    "import fs from 'node:fs'; import {sum} from './calc.mjs';test('sum',()=>{"+
    "assert.equal(sum(1,2),3); assert.equal(fs.existsSync('Panel.tsx'),false);"+
    "assert.equal(fs.existsSync('parser.cjs'),false)})")
  await put('calc.mjs','export const sum=(a,b)=>a+b')
  await put('panel.css','body {\n  width broken;\n}')
  await put('Panel.tsx','const C = () => <div>')
  const css=await runChecks(dir,paths,undefined,options)
  assert.equal(css.ok,false)
  assert.match(css.output,/panel\.css CSS 2:3/)
  await put('panel.css','body { display: grid }')
  const tsx=await runChecks(dir,paths,undefined,options)
  assert.equal(tsx.ok,false)
  assert.match(tsx.output,/Panel\.tsx TSX/)
  await put('Panel.tsx','const C = () => <div/>')
  const ok=await runChecks(dir,paths,undefined,options)
  assert.equal(ok.ok,true,ok.output)
  assert.deepEqual(ok.names,['sum'])
  assert.match(ok.staticReport,/CSS.*未验证.*视觉.*\nTSX/)
  const unrelated=await runChecks(dir,paths,undefined,{...options,targets:['Panel.tsx']})
  assert.equal(unrelated.ok,false)
  assert.equal(unrelated.classification,'evidence')
})

test('approved TSX paths work alongside a tested implementation, never as a standalone contract',async t=>{
  const {dir:home}=await fixture(t)
  const id='sample',root=join(home,'example')
  const dir=join(home,'.maoe-independent','intake','projects',id)
  await mkdir(dir,{recursive:true,mode:0o700})
  await mkdir(root)
  await ensureProjectGit(root,{initialize:true})
  const p={root,id,parked:false,identity:await directory(root,false),include:['src']}
  await writeFile(join(dir,'project.json'),JSON.stringify(p),{mode:0o600})
  let calls=0
  const propose=files=>contract({home,id,owner:home,linked:true},
    {project:id,goal:'检查组件和加法',files,subscriptions:{codex:2,kimi:2},timeoutMs:30000,maxRepairs:1},
    async()=>{calls++;return {verified:true,repository:123,full:'fixture/example'}})
  await assert.rejects(propose(['src/Panel.tsx']),{code:'TEST_TARGET'})
  await assert.rejects(propose(['src/Panel.tsx','src/a.css']),{code:'TEST_TARGET'})
  await assert.rejects(propose(['other/Panel.tsx','src/add.mjs']),{code:'INPUT'})
  await assert.rejects(propose(['src/Panel.test.tsx','src/add.mjs']),{code:'INPUT'})
  assert.equal(calls,0)
  const files=['src/Panel.tsx','src/add.mjs','src/style.css']
  const result=await propose(files)
  assert.equal(calls,1)
  assert.deepEqual(result.spec.files,files)
  assert.deepEqual(result.spec.tests,['src/maoe.test.mjs'])
})

test('each target must be loaded across the union of independently checked suites',isolated,async t=>{
  const {dir,put}=await fixture(t)
  const targets=['a.mjs','b.mjs']
  const options={classify:true,collectNames:true,targets}
  const imports="import test from 'node:test';import assert from 'node:assert/strict';"
  await put('a.mjs','export const a = 1')
  await put('b.mjs','export const b = 2')
  await put('a.test.mjs',imports+"import {a} from './a.mjs';test('first',()=>assert.equal(a,1))")
  const paths=[...targets,'a.test.mjs','b.test.mjs']
  await put('b.test.mjs',imports+"import {a} from './a.mjs';test('second',()=>assert.equal(a,1))")
  const partial=await runChecks(dir,paths,undefined,options)
  assert.equal(partial.ok,false)
  assert.equal(partial.classification,'evidence')
  assert.deepEqual(partial.loadedTargets,['a.mjs'])
  assert.match(partial.output,/未加载.*b\.mjs/)
  await put('b.test.mjs',imports+"test('second',async()=>{const {b}=await import('./b.mjs');assert.equal(b,2)})")
  const full=await runChecks(dir,paths,undefined,options)
  assert.equal(full.ok,true,full.output)
  assert.deepEqual(full.loadedTargets,targets)
  assert.deepEqual(full.names,['first','second'])
  await put('b.test.mjs',imports+"import {b} from './b.mjs';test('empty',()=>b)")
  const empty=await runChecks(dir,paths,undefined,options)
  assert.equal(empty.ok,false)
  assert.equal(empty.classification,'evidence')
})

test('64 scoped files fit and static-only JSX, SCSS and LESS cannot enter executable checks',isolated,async t=>{
  const {dir,put}=await fixture(t)
  const paths=['Panel.jsx','style.scss','layout.less','a.mjs','a.test.mjs']
  for(const p of paths.slice(0,3))assert.equal(moduleTarget(p),false)
  await put('Panel.jsx','throw Error("never execute"); export const view = <span/>')
  await put('style.scss','$width: 20px; .a { width: $width }')
  await put('layout.less','@width: 20px; .a { width: @width }')
  await put('a.mjs','export const a = 1')
  await put('a.test.mjs',"import test from 'node:test';import assert from 'node:assert/strict';"+
    "import fs from 'node:fs';import {a} from './a.mjs';test('scope',()=>{assert.equal(a,1);"+
    "for(const path of ['Panel.jsx','style.scss','layout.less'])assert.equal(fs.existsSync(path),false)})")
  while(paths.length<64){
    const path='note'+paths.length+'.md'
    await put(path,'context')
    paths.push(path)
  }
  const options={classify:true,collectNames:true,targets:paths.slice(0,4)}
  const full=await runChecks(dir,paths,undefined,options)
  assert.equal(full.ok,true,full.output)
  assert.match(full.staticReport,/JSX.*仅检查语法/)
  assert.match(full.staticReport,/SCSS、LESS.*静态材料/)
  const over=await runChecks(dir,[...paths,'extra.md'],undefined,options)
  assert.equal(over.ok,false)
  assert.match(over.output,/64/)
  await put('Panel.jsx','const view = <div></span>')
  assert.match((await runChecks(dir,['Panel.jsx'])).output,/JSX 语法检查未通过/)
})

test('TypeScript runs after stripping in the jitless test sandbox and its assertion control',isolated,async t=>{
  const {dir,put}=await fixture(t)
  await put('math.ts','export const twice=(n:number):number=>n*2')
  await put('worker.mts',"import {twice} from './math.ts';export const result=twice(3)")
  await put('worker.test.mjs',"import test from 'node:test';import assert from 'node:assert/strict';"+
    "import {result} from './worker.mts';test('typed',()=>{assert.equal(result,6);"+
    "assert.equal(typeof WebAssembly,'undefined');assert.equal(process.env.MAOE_OBSERVATIONS,undefined)})")
  const targets=['math.ts','worker.mts']
  const result=await runChecks(dir,[...targets,'worker.test.mjs'],undefined,
    {classify:true,collectNames:true,targets})
  assert.equal(result.ok,true,result.output)
  assert.deepEqual(result.loadedTargets,targets)
  assert.deepEqual(result.names,['typed'])
})

test('full static component batch is syntax checked, including its final file',isolated,async t=>{
  const {dir,put}=await fixture(t)
  const paths=Array.from({length:64},(_,i)=>'Panel'+i+(i%2?'.tsx':'.jsx'))
  for(const path of paths)await put(path,'export const C = () => <div />')
  await put(paths.at(-1),'export const C = () => <div></span>')
  const invalid=await runChecks(dir,paths)
  assert.equal(invalid.ok,false)
  assert.match(invalid.output,/Panel63\.tsx TSX 语法检查未通过/)
})
