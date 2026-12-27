import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdir,mkdtemp,readFile,realpath,rm,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'
import {clean,readSource,writeSource} from './project-files.mjs'
import {projectDirectory,projectProof} from './project-proof.mjs'
import {compose} from './composition.mjs'
import * as checks from './project-tests.mjs'

const sandbox={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE,TYPESCRIPT].every(p=>existsSync(p))}
const fraction='14159265359',pi='3.'+fraction
const host='scene.ts'
const shader=expr=>'const fragmentShader = '+String.fromCharCode(96)+'\n'+
  'precision highp float;\nvoid main() {\n  '+expr+'\n  gl_FragColor = vec4(1.0);\n}\n'+String.fromCharCode(96)+';'
const source=shader('const float PI = '+pi+';')
const candidate=(text,name=host)=>new Map([[name,Buffer.from(text)]])
const run=(text,name=host)=>checks.checkAssemblySyntax(candidate(text,name),[name])

test('028 general source readers still block eleven phone-like digits even in a shader',sandbox,async t=>{
  const dir=await mkdtemp(join(tmpdir(),'maoe-syntax-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const shorter=source.replace(pi,pi.slice(0,-1))
  assert.equal(clean(shorter),true)
  assert.equal(clean(source),false)
  await writeFile(join(dir,host),source,{mode:0o600})
  await assert.rejects(readSource(dir,host))
  await assert.rejects(writeSource(dir,'copy.ts',source))
  assert.equal((await checks.runChecks(dir,[host])).ok,false)
  await writeFile(join(dir,host),shorter)
  assert.equal((await checks.runChecks(dir,[host])).ok,true)
})
test('028 assembly parses the original static shader without returning its bytes',sandbox,async()=>{
  const files=candidate(source)
  files.set('unused.ts',Buffer.from('const invalid ='))
  const result=await checks.checkAssemblySyntax(files,[host])
  assert.equal(result.ok,true)
  assert.equal(result.syntaxOnly,true)
  assert.equal(files.get(host).toString(),source)
  assert.doesNotMatch(JSON.stringify(result),/scene|shader|14159265359/i)
  assert.equal((await run(shader('float a=sin('+pi+') * -'+pi+';').replaceAll('\n','\r\n'))).ok,true)
  assert.equal((await run(shader('float a=PI;').replace('void main()', '#define PI '+pi+'\nvoid main()'))).ok,true)
  assert.equal((await run('const options = {vertexShader:'+source.slice(source.indexOf('=')+1,-1)+'};','src/page.tsx')).ok,true)
})
test('028 unchanged privacy scope outside a GLSL number',sandbox,async()=>{
  for(const text of [
    'const n = '+pi+';', 'const shader = "'+pi+'";',
    'const shader = "const float a = '+pi+';";',
    'const contact = "'+fraction+'";', 'const contact = "+86 '+fraction+'";',
    shader('const float x = '+fraction+'.0;'), shader('float x = '+fraction+';'),
    shader('// float x = '+pi+';'), shader('/* const float x = '+pi+'; */'),
    shader('float x = 1.; // '+fraction), shader('float x=1.;\n#pragma note '+pi),
    '// '+source.replaceAll('\n',' '), '/* '+source+' */',
    source+'\nconst contact = "'+fraction+'";', source+'\nconst token = "sensitive";',
    source+'\nconst email = "demo@example.invalid";', source+'\n// '+pi,
    source+'\nconst other = "'+pi+'";',source+'\nconst other = '+pi+';'
  ]){
    const result=await run(text)
    assert.equal(result.ok,false)
    assert.doesNotMatch(JSON.stringify(result),/scene|14159265359|sensitive|example|contact|fragmentShader/)
  }
})
test('028 assembly keeps original parser limits, never runs scripts or test entries',sandbox,async()=>{
  assert.equal((await run(source+'\nconst broken = ;')).ok,false)
  assert.equal((await run(source+'\nenum A { X }')).ok,false)
  assert.equal((await run('throw new Error("not executable")','src/code.mjs')).ok,true)
  assert.equal((await run('throw new Error("not executable")','src/code.test.mjs')).ok,false)
  assert.equal((await run('const ok=1','../outside.ts')).ok,false)
  assert.equal((await run('const ok=1','src/x.tsx')).ok,true)
  assert.equal((await run('const x = <div>','src/x.tsx')).ok,false)
  assert.equal((await checks.checkAssemblySyntax(new Map(),[host])).ok,false)
  assert.equal((await checks.checkAssemblySyntax(candidate(source),[host],AbortSignal.abort())).ok,false)
  assert.equal((await checks.checkAssemblySyntax(candidate(source),[host,host])).ok,false)
  assert.equal((await checks.checkAssemblySyntax(new Map([[host,Buffer.from([0xff])]]),[host])).ok,false)
  assert.equal((await run(' '.repeat(160*1024+1))).ok,false)
})

test('028 sealed composition checks intact shader bytes and replays only the changed body',sandbox,async t=>{
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-shader-fixture-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const root=join(dir,'fixture'),target='src/host.ts',unit='src/update.ts',suite='src/add.test.mjs'
  const header='export function update(r:{n:number}):void {'
  const old='  r.n-=1',next='  r.n+=1'
  const original=[header,old,'}',source,''].join('\n')
  await mkdir(join(root,'src'),{recursive:true})
  await writeFile(join(root,target),original)
  const profile={id:'demo',root,identity:await projectDirectory(root),include:['src']}
  const proof=await projectProof(profile),order='c'.repeat(64)
  const beforeHash=createHash('sha256').update(old).digest('hex')
  const block={order,source:unit,targets:[target],first:2,last:2,beforeHash,fragment:'body',pickFirst:2,pickLast:2}
  const input={base:proof.version,blocks:[block]}
  const spec={files:[unit],tests:[suite],context:[],sourceMode:'contract',local:[target],
    red:{header,first:2,last:2,beforeHash}}
  const files={[unit]:[header,next,'}'].join('\n'),
    [suite]:"import test from 'node:test';import assert from 'node:assert/strict';"+
      "import {update} from './update.ts';test('add',()=>{const r={n:0};update(r);assert.equal(r.n,1)})"}
  const options={primary:order,input,dir,guard:async()=>{},
    load:async()=>({run:{stamp:{},proof,profile,spec},files,frame:'d'.repeat(64)})}
  const plan=await compose(options)
  assert.equal(plan.status,'preview')
  const accepted={...input,confirm:plan.seal}
  assert.equal((await compose({...options,input:accepted})).status,'assembled')
  const checked=await compose({...options,input:{...accepted,check:true}})
  assert.equal(checked.status,'rechecked')
  assert.equal(checked.partialReplay,true)
  assert.equal(checked.canAccept,false)
  assert.equal(checked.replay.rows[0].before.kind,'assertion')
  assert.equal(checked.replay.rows[0].after.ok,true)
  assert.doesNotMatch(JSON.stringify(checked),/14159265359|fragmentShader/)
  assert.equal(await readFile(join(root,target),'utf8'),original)
  assert.equal(await readFile(join(checked.directory,target),'utf8'),original.replace(old,next))
})
