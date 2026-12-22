import assert from 'node:assert/strict'
import test from 'node:test'
import {createHash} from 'node:crypto'
import {deflateSync} from 'node:zlib'
import {mkdir,mkdtemp,readFile,readdir,realpath,rename,rm,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {directory} from './lab-entry.mjs'
import {ensureProjectGit} from './git-policy.mjs'
import {cloudProject} from './cloud-git.mjs'
import {projectCloudGate,verifyProjectCloud} from './cloud-gate.mjs'
import {createProjects} from './projects.mjs'

async function sample(root){
  const git=join(root,'.git')
  await ensureProjectGit(root,{initialize:true})
  // This fixture never stages files, signs anything or creates Git remotes.
  async function object(type,body){
    const bytes=Buffer.concat([Buffer.from(type+' '+Buffer.byteLength(body)+'\0'),Buffer.from(body)])
    const id=createHash('sha1').update(bytes).digest('hex')
    const dir=join(git,'objects',id.slice(0,2))
    await mkdir(dir,{recursive:true})
    await writeFile(join(dir,id.slice(2)),deflateSync(bytes))
    return id
  }
  const blob=await object('blob','export const flag=true\n')
  const tree=await object('tree',Buffer.concat([Buffer.from('100644 app.js\0'),Buffer.from(blob,'hex')]))
  const who='Fixture <fixture@example.invalid> 1234567000 +0000\n'
  const head=await object('commit','tree '+tree+'\nauthor '+who+'committer '+who+'\nfixture\n')
  await writeFile(join(git,'refs/heads/main'),head+'\n')
  return ensureProjectGit(root)
}

async function fixture(t){
  const owner=await realpath(await mkdtemp(join(tmpdir(),'maoe-gate-')))
  t.after(()=>rm(owner,{force:true,recursive:true}))
  const base=join(owner,'.maoe-independent'),root=join(owner,'example'),dir=join(owner,'copies')
  const id='alpha',main={id:'maoe',owner,home:owner,linked:false},lab={owner,id,linked:true}
  const folder=join(base,'intake','projects',id),file=join(folder,'project.json')
  await mkdir(folder,{recursive:true,mode:0o700})
  await mkdir(root)
  const p={id,root,identity:await directory(root,false),include:['app.js'],parked:false}
  const setRegistration=async patch=>writeFile(file,JSON.stringify({...p,...patch}),{mode:0o600})
  await setRegistration()
  const local=await sample(root)
  const user={login:'fixture-owner',id:123},calls=[]
  const repo={id:456,owner:user,private:true,full_name:'fixture-owner/maoe-alpha',permissions:{push:true},archived:false}
  const transport={
    async who(){calls.push('who');return user},
    async create(){calls.push('create');return repo},
    async read(){calls.push('read');return repo},
    async probe(){calls.push('probe')},
  }
  async function bind(){
    await cloudProject(p,local,{owner,transport,initialize:true})
    calls.length=0
  }
  const states=new Map(),jobs=[]
  const store={
    async keys(){return [...states.keys()]},
    async read(key){return structuredClone(states.get(key))},
    async write(key,value){states.set(key,structuredClone(value))},
    start(title){
      const job={id:title,done:Promise.resolve()}
      jobs.push(job)
      return job
    },
    stop(){},
  }
  const engine={profiles:['codex','deepseek','kimi'].map(id=>({id,ready:true})),
    project:()=>assert.fail('no model execution in gate tests')}
  const authorize=projectCloudGate(main,{transport})
  const service=()=>createProjects({store,engine,dir,roots:[root],authorize})
  const api=await service()
  const [{id:project,head}]=(await api.request({action:'list'})).projects
  const study={action:'start',project,head,text:'研究这个项目'}
  const maintain={action:'maintain',project,head,files:['app.js'],goals:['复现','验证'],confirm:true}
  return {owner,root,dir,file,repo,lab,p,calls,transport,service,setRegistration,bind,states,jobs,
    study,maintain,request:api.request}
}

test('picker authorization alone cannot start a project or maintenance, and a failed gate cannot leave copies',async t=>{
  const f=await fixture(t)
  for(const action of [f.study,f.maintain])
    await assert.rejects(f.request(action),{code:'UNBOUND'})
  assert.deepEqual(f.calls,[])
  await f.bind()
  await f.setRegistration({parked:true})
  await assert.rejects(f.request(f.study),{code:'UNBOUND'})
  await f.setRegistration()
  await assert.rejects(f.request({...f.study,project:'0'.repeat(32)}),{code:'UNBOUND'})
  assert.deepEqual(f.calls,[])
  f.repo.permissions.push=false
  await assert.rejects(f.request(f.maintain),{code:'UNBOUND'})
  assert.deepEqual(f.calls,['who','read'])
  assert.deepEqual(await readdir(f.dir),[])
  assert.equal(f.states.size+f.jobs.length,0)
})

test('DSH study and maintenance use live pins, history and stop stay offline, every continuation is rechecked',async t=>{
  const f=await fixture(t)
  await f.bind()
  const {id}=await f.request(f.study)
  assert.deepEqual(f.calls,['who','read','probe'])
  const {binding}=f.states.get(id)
  assert.match(binding,/^[a-f0-9]{64}$/)
  assert.equal(await readFile(join(f.dir,id,'app.js'),'utf8'),'export const flag=true\n')
  const api=await f.service() // restart marks synthetic pending research interrupted
  f.calls.length=0
  const record=await api.request({action:'get',id})
  assert.equal(record.status,'interrupted')
  assert.ok(!Object.hasOwn(record,'binding'))
  await api.request({action:'list'})
  await api.request({action:'stop',id})
  assert.deepEqual(f.calls,[])
  f.repo.id=1001
  for(const action of ['continue','approve','repair','retry','amend']){
    await assert.rejects(api.request({action,id,revision:record.revision,text:'继续'}),{code:'UNBOUND'})
  }
  assert.equal(f.calls.filter(c=>c==='read').length,5)
  assert.equal(f.jobs.length,1)
  f.repo.id=456
  f.calls.length=0
  await api.request(f.maintain)
  assert.deepEqual(f.calls,['who','read','probe'])
  assert.equal(f.jobs.length,2)
})

test('lab and linked CLI are scoped to the same active registration, including after a root change',async t=>{
  const f=await fixture(t)
  await f.bind()
  const options={transport:f.transport}
  const linked=await verifyProjectCloud(f.lab,options)
  assert.equal(await projectCloudGate(f.lab,options)(f.study,[f.root]),linked)
  assert.deepEqual(f.calls,['who','read','probe','who','read','probe'])
  f.calls.length=0
  for(const account of [{...f.lab,id:'beta'},{...f.lab,linked:false}]){
    await assert.rejects(projectCloudGate(account,options)(f.study,[f.root]),{code:'UNBOUND'})
    await assert.rejects(verifyProjectCloud(account,options),{code:'UNBOUND'})
  }
  await rename(f.root,f.root+'-old')
  await mkdir(f.root)
  await assert.rejects(verifyProjectCloud(f.lab,options),{code:'UNBOUND'})
  await assert.rejects(f.request(f.study),{code:'UNBOUND'})
  assert.deepEqual(await readdir(f.root),[])
  assert.deepEqual(f.calls,[])
})

test('new controller binding cannot inherit a prior project run even if its head is unchanged',async t=>{
  const f=await fixture(t)
  await f.bind()
  const {id}=await f.request(f.study)
  const previous=f.states.get(id)
  const pin=join(f.owner,'.maoe-independent','git-remotes','alpha.json')
  const data=JSON.parse(await readFile(pin,'utf8'))
  f.repo.id=999
  await writeFile(pin,JSON.stringify({...data,repository:f.repo.id}))
  const next=await f.service()
  const record=await next.request({action:'get',id})
  await assert.rejects(next.request({action:'retry',id,revision:record.revision}),{code:'UNBOUND'})
  assert.equal(f.states.get(id).binding,previous.binding)
  assert.equal(f.jobs.length,1)
})
