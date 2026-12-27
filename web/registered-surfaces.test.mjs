import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {realpath,mkdtemp,mkdir,writeFile,readdir,rm,symlink} from 'node:fs/promises'
import {dirname,join} from 'node:path'
import {tmpdir} from 'node:os'
import {buildRegistered} from './registered-build.mjs'
import {buildPreview} from './composition-build.mjs'
import {projectProof,boundLocalImports} from './project-proof.mjs'
import {directory} from './lab-entry.mjs'
import {digest} from './studio-delegate.mjs'
import {face} from '../adapters/douyin/offline-face.mjs'

const food='src/components/cherry-cookie-panel.tsx',child='src/ui/cookie-view.ts'
const index='src/config/layout/index.ts',table='src/config/layout/rows.json'
const page='src/page.ts',routing='config/card-routing.json'
async function setup(t,more={}){
  const store=await mkdtemp(join(await realpath(tmpdir()),'surface-'))
  t.after(()=>rm(store,{force:true,recursive:true}))
  const root=join(store,'project')
  await mkdir(root,{mode:0o700})
  const git=(...args)=>execFileSync('/usr/bin/git',['-c','core.hooksPath=/dev/null',...args],{
    cwd:root,env:{HOME:store,PATH:'/usr/bin:/bin',GIT_CONFIG_GLOBAL:'/dev/null',
      GIT_CONFIG_NOSYSTEM:'1',GIT_ALLOW_PROTOCOL:'',GIT_TERMINAL_PROMPT:'0'}})
  git('init','-q','--template=','--initial-branch=main')
  const data={
    [page]:"export const n=1",
    'config/index.ts':'export default {}','package.json':'{}',
    [routing]:'{"cardData":{"serviceDomain":"open"}}',
    'opencard/package.json':'{}','opencard/pnpm-lock.yaml':'lockfileVersion: "9.0"',
    'opencard/config/index.ts':'export default {}',
    'opencard/src/view.tsx':'export const view = <div/>',
    ...more
  }
  async function put(k,v){
    await mkdir(dirname(join(root,k)),{recursive:true})
    await writeFile(join(root,k),v)
  }
  for(const [k,v] of Object.entries(data))await put(k,v)
  git('add','.')
  git('-c','user.name=Test','-c','user.email=test@example.invalid','-c','commit.gpgSign=false','commit','-q','-m','test')
  const profile={id:'card_1234567_ext',identity:await directory(root),root,
    include:['src','config','package.json','opencard',...(more['shared/rows.ts']?['shared']:[])],parked:false}
  const proof=await projectProof(profile)
  const input={base:proof.version,buildInputs:['opencard/config/index.ts']}
  const noop=async()=>{}
  const calls=[]
  const props={profile,store,release:'a'.repeat(40),guard:noop,verifyRelease:noop,
    verifyRemote:async()=>({verified:true,repository:12,created:false}),
    compile:opts=>buildPreview({...opts,adapter:{face:{...face,compile:async args=>{
      calls.push('face')
      assert.equal(args.source,join(root,'opencard'))
      assert.deepEqual(args.routing,{cardType:'interest',serviceDomain:'open'})
      assert.deepEqual((await readdir(args.root)).sort(),['config','package.json','pnpm-lock.yaml','src'])
      for(const name of ['node_modules','.maoe-h5','dist'])await mkdir(join(args.root,name))
      const dist=join(args.root,'dist')
      for(const k of ['app.json','card.js','card.ttml','card.json'])await writeFile(join(dist,k),'{}')
      return {ok:true,code:'OK',dist,dependencies:digest('deps')}
    }}}})
  }
  const pin=(from,path)=>({from,path,sha256:digest(data[path])})
  return {profile,proof,pin,put,calls,root,go:v=>buildRegistered({...props,input:{...input,...v}})}
}

test('TT face projects one subtree and binds host routing, cannot reuse a landing confirmation',async t=>{
  const {go,calls}=await setup(t)
  const landing=await go()
  const request={surface:'face'}
  const p=await go(request)
  assert.notEqual(p.seal,landing.seal)
  assert.equal(landing.candidate,p.candidate)
  await assert.rejects(go({...request,confirm:landing.seal}),{code:'APPROVAL'})
  const out=await go({...request,confirm:p.seal})
  assert.equal(out.status,'built')
  assert.equal(out.build.files,4)
  assert.equal(out.accepted,false)
  assert.equal(out.platform,false)
  assert.equal(out.projection,p.projection)
  await assert.rejects(go({...request,confirm:p.seal}),{code:'BUILD_REPLAYED'})
  assert.deepEqual(calls,['face'])
  await symlink('card.js',join(out.build.directory,'extra.js'))
  await assert.rejects(face.manifest(out.build.directory))
})
test('surface names and routing are finite and never inferred from missing values',async t=>{
  const {go}=await setup(t,{[routing]:'{}'})
  await assert.rejects(go({surface:'post'}),{code:'INPUT'})
  await assert.rejects(go({surface:'face'}),{code:'FACE_ROUTING'})
  assert.equal((await go()).status,'preview')
})
test('tracked alias chain may supplement local compilation only, never expand inventory',async t=>{
  const {pin,go,profile,proof,put}=await setup(t,{
    [page]:"import Widget from '@/components/cherry-cookie-panel'; export default Widget",
    [food]:"import {count} from '@/ui/cookie-view'; export default function Panel(){return <div>{count}</div>}",
    [child]:'export const count=5'
  })
  const localImports=[pin(page,food),pin(food,child)]
  await assert.rejects(boundLocalImports(profile,proof,localImports))
  const ok=await go({localImports})
  assert.equal(ok.status,'preview')
  assert.equal(ok.files,(await go()).files+2)
  const forged=[pin(page,child)]
  await assert.rejects(go({localImports:forged}),{code:'IMPORT_UNPROVEN'})
  await put(child,'export const count=6')
  localImports[1].sha256=digest('export const count=6')
  await assert.rejects(go({localImports}),{code:'BUILD_TRACKING'})
})
test('a pure erased type needs an unambiguous proven TypeScript source',async t=>{
  const example={
    [page]:"import {list} from './config/layout'; export default list",
    [index]:'import type {Row} from "../../../shared/rows"\nimport rows from "./rows.json"\nexport const list=rows as Row[]',
    [table]:'[{"phase":"demo_user_ready"}]',
    'shared/rows.ts':'export type Row={phase:string}'
  }
  for(const ambiguous of [false,true]){
    const {go,pin}=await setup(t,{...example,...(ambiguous?{'shared/rows.js':'export default null'}:{})})
    const req={localImports:[pin(page,index),pin(index,table)]}
    if(ambiguous)await assert.rejects(go(req),{code:'LOCAL_IMPORT_TYPE_SCOPE'})
    else assert.equal((await go(req)).status,'preview')
  }
})
test('erased table types may use a proven sibling of the card source, never extend the registered tree',async t=>{
  const type='opencard/common-types/rows'
  for(const variant of ['present','missing','conflict','runtime']){
    const {go,pin}=await setup(t,{
      [page]:"import {list} from './config/layout'; export default list",
      [index]:'import '+(variant==='runtime'?'':'type ')+'{Row} from "../../../'+type+'"\n'+
        'import rows from "./rows.json"\nexport const list=rows as Row[]',
      [table]:'[{"phase":"demo_user_ready"}]',
      ...(variant==='missing'?{}:{[type+'.ts']:'export type Row={phase:string}'}),
      ...(variant==='conflict'?{[type+'.js']:'export default false'}:{})
    })
    const req={localImports:[pin(page,index),pin(index,table)]}
    if(variant==='present')assert.equal((await go(req)).status,'preview')
    else await assert.rejects(go(req),e=>e.code.startsWith('LOCAL_IMPORT_'))
  }
})
test('offline palette needs a static side-effect import, Git and a declarations-only sheet',async t=>{
  const from='opencard/src/view.tsx',path='opencard/src/tokens.generated.css'
  for(const [statement,sheet,code] of [
    ["import '@/tokens.generated.css'",'/* @generated */ page { --primary: #123; }',null],
    ["import '@/tokens.generated.css'",'page { --primary: url(./image.png); }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --secret: abc; }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --sessionId: abc; }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --localUserID: abc; }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --menuBackground: #abc; }',null],
    ["import colors from '@/tokens.generated.css'",'page { --fg: #123; }','IMPORT_UNPROVEN'],
    ["import '@/other.css'",'page { --fg: #123; }','IMPORT_UNPROVEN']
  ]){
    const {go,proof,profile,pin}=await setup(t,{[from]:statement+';export const view=<div/>',[path]:sheet})
    const localImports=[pin(from,path)]
    await assert.rejects(boundLocalImports(profile,proof,localImports))
    if(code)await assert.rejects(go({surface:'face',localImports}),{code})
    else{
      const p=await go({surface:'face',localImports})
      assert.equal(p.status,'preview')
      assert.equal(p.candidate,(await go({localImports})).candidate)
      assert.equal(p.canAccept,false)
    }
  }
})
test('the graphics type exemption is bound to a unique proven card file in the host',async t=>{
  const importer='opencard/src/view.tsx',module='opencard/src/ui/cherry-cookie-view.ts'
  const type='opencard/model-types/fruit'
  for(const present of [true,false]){
    const {go,pin}=await setup(t,{
      [importer]:"import {color} from './ui/cherry-cookie-view'; export const view=<div>{color}</div>",
      [module]:"import type {Fruit} from '../../model-types/fruit'\nexport const color=(f:Fruit)=>f.hue",
      ...(present?{[type+'.ts']:'export type Fruit={hue:string}'}:{})
    })
    const req={surface:'face',localImports:[pin(importer,module)]}
    if(present)assert.equal((await go(req)).status,'preview')
    else await assert.rejects(go(req),{code:'LOCAL_IMPORT_SOURCE_POLICY'})
  }
})
test('one bounded data join with local string formatting is offline only and cannot call arbitrary parameters',async t=>{
  const other='src/config/layout/colors.json'
  const body=[
    'import rows from "./rows.json"; import colors from "./colors.json"',
    'const palette=colors as {items:{id:number,code:string}[]}',
    'export const joined=rows.map(r=>({...r,tint:palette.items.find(c=>c.id===r.id)?.code}))',
    'export function display(label: string | undefined, value: number){',
    ' if (!label) return ""',
    ' if (label.includes("A")) return rows[0].title.replace("{n}", String(value))',
    ' return label',
    '}'
  ].join('\n')
  for(const variant of ['ok','large','untyped','unguarded','callback','repeat','target','inline','wrongType']){
    const data=Array.from({length:variant==='large'?1024:2},(_,i)=>({id:i,title:'A'}))
    const {go,pin,profile,proof}=await setup(t,{
      [page]:"import {joined} from './config/layout'; export default joined",
      [index]:variant==='inline'?body.replace('rows.map','['+'0,'.repeat(1025)+'].map'):
        variant==='untyped'?body.replace('label: string','label: any'):
        variant==='callback'?body.replace('String(value)','()=>value'):
          variant==='repeat'?body.replace('items.find','items.map'):
          variant==='unguarded'?body.replace('if (!label)','if (!value)'):
            variant==='target'?body.replace('rows[0].title.replace','label.replace'):body,
      [table]:JSON.stringify(data),[other]:variant==='wrongType'?'{"items":"blue"}':'{"items":[{"id":0,"code":"blue"}]}'
    })
    const entries=[pin(page,index),pin(index,table),pin(index,other)]
    if(variant==='ok'){
      await assert.rejects(boundLocalImports(profile,proof,entries))
      assert.equal((await go({localImports:entries})).status,'preview')
    }else await assert.rejects(go({localImports:entries}),
      {code:['large','wrongType'].includes(variant)?'LOCAL_IMPORT_DATA_LIMIT':'LOCAL_IMPORT_TABLE_POLICY'})
  }
})
