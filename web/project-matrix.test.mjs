// Repeatable end-to-end fixture. Real DSH jobs and JSON store, Git, file
// capabilities and sandbox. No billing and no reads of a personal project.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {mkdir,mkdtemp,rm,writeFile,readFile,realpath} from 'node:fs/promises'
import {setTimeout as delay} from 'node:timers/promises'
import {loadHarness} from './harness.mjs'
import {nativeFoundation} from './native-services.mjs'
import {createProjects} from './projects.mjs'
import {projectPicker} from './project-picker.mjs'
import {members} from './project-tools.mjs'

const bin=process.env.DSH_BIN
test('two repositories, long history, actual DSH restart, explicit release and real isolated checks',{
  skip:!bin||!existsSync(bin)||process.arch!=='arm64'||process.platform!=='darwin',timeout:90000,
},async t=>{
  const root=await realpath(await mkdtemp(join(tmpdir(),'maoe-replay-')))
  t.after(()=>rm(root,{recursive:true,force:true}))
  const {Context,load}=await loadHarness(bin)
  let host,app,selected,calls=0,readBack=0
  const picker=projectPicker(root,async()=>selected)
  const targets={codex:'core.mjs',deepseek:'view.mjs',kimi:'check.test.mjs'}
  const engine={profiles:members.map(id=>({id,ready:true,model:'offline'})),
    async project(id,{prompt,invoke,tools}){
      calls++
      const has=name=>tools.some(tool=>tool.name===name)
      const task=JSON.parse(prompt.slice(prompt.indexOf('\n')+1))
      const answer={text:'离线测试 '+id,input:1,output:1,model:'offline'}
      if(has('vote'))await invoke('vote',{agree:true,reason:'fixture'})
      else if(has('write_file')){
        const file={
          codex:'export const sum = (x,y)=>x+y',
          deepseek:'import {sum} from "./core.mjs"\nexport const label=(x,y)=>"合计"+sum(x,y)',
          kimi:'import test from "node:test"\nimport assert from "node:assert/strict"\nimport {label} from "./view.mjs"\ntest("adds",()=>assert.equal(label(3,4),"合计7"))',
        }
        await invoke('write_file',{path:targets[id],content:file[id]})
        const result=JSON.parse(await invoke('test_project',{}))
        assert.equal(result.ok,true,result.output)
      }else{
        const source=await invoke('read_file',{path:'source.mjs'})
        assert.ok(source.includes(task.project))
        if(task.previousRounds){
          let data='',offset=0
          for(let i=0;i<12;i++){
            const part=await invoke('read_history',{round:1,offset})
            const more=/\n（续读 offset=(\d+)）$/.exec(part)
            data+=more?part.slice(0,more.index):part
            if(!more)break
            offset=Number(more[1])
          }
          const history=JSON.parse(data)
          assert.equal(history.goal,'启动 '+task.project)
          assert.ok(history.rows[0].text.endsWith('长上下文尾部 '+task.project))
          assert.ok(task.lastReview.length===3)
          readBack++
        }
        if(has('propose'))await invoke('propose',{goal:'离线合成',acceptance:['加法通过'],
          assignments:members.map(owner=>({owner,path:targets[owner]}))})
        answer.text='长记录'.repeat(1600)+'长上下文尾部 '+task.project
      }
      return answer
    }}
  async function restart(){
    await app?.close()
    await host?.fiber.dispose()
    host=new Context()
    await host.plugin((await load('dsh-storage')).default)
    await host.plugin(await load('dsh-storage-json'),{root:join(root,'host')})
    await host.plugin(await load('dsh-storage-domain'),{backend:'json'})
    await host.plugin((await load('dsh-jobs-local')).default,{})
    await host.plugin((await load('dsh-skill')).default,{})
    const release=host.jobs.attachController('maoe')
    host.effect(()=>release)
    const store=await nativeFoundation(host,load,{dir:join(root,'state'),projects:true})
    app=await createProjects({dir:join(root,'copies'),engine,picker,store})
  }
  await restart()
  try{
    const ask=(action,extra)=>app.request({action,...extra})
    async function end(id){
      for(let i=0;i<3000&&app.busy();i++)await delay(10)
      assert.ok(!app.busy())
      return ask('get',{id})
    }
    assert.deepEqual(await ask('pick'),{project:null})
    await assert.rejects(ask('pick',{path:root}),{code:'INPUT'})
    for(const name of ['读书记录','费用计算']){
      selected=join(root,name)
      await mkdir(selected)
      const git=(...args)=>execFileSync('/usr/bin/git',['-c','core.hooksPath=/dev/null',
        '-c','user.name=Fixture','-c','user.email=demo@example.invalid',...args],
        {cwd:selected,env:{PATH:'/usr/bin:/bin',GIT_CONFIG_GLOBAL:'/dev/null',GIT_CONFIG_NOSYSTEM:'1'}})
      git('init','-q')
      await writeFile(join(selected,'source.mjs'),'// '+name)
      git('add','.')
      git('commit','-qm','fixture')
      const {project}=await ask('pick')
      const {head}= (await ask('list')).projects.find(p=>p.id===project)
      const {id}=await ask('start',{project,head,text:'启动 '+name})
      let result=await end(id)
      for(let i=0;i<3;i++){
        assert.equal(result.status,'ready',result.code)
        await restart()
        await ask('continue',{id,revision:result.revision,text:'承接初始目标，第 '+(i+2)+' 轮'})
        result=await end(id)
      }
      assert.equal(result.status,'ready',result.code)
      await restart()
      await ask('approve',{id,revision:result.revision,hash:result.plan.hash})
      const done=await end(id)
      assert.equal(done.status,'complete',JSON.stringify(done.rounds.at(-1).rows.map(r=>[r.id,r.code,r.tools.at(-1)?.output])))
      assert.match(done.test.output,/node:test 共 1 项通过/)
      assert.equal(await readFile(join(selected,'source.mjs'),'utf8'),'// '+name)
      assert.ok(!existsSync(join(selected,'core.mjs')))
    }
    assert.equal(calls,54)
    assert.equal(readBack,18)
    assert.equal((await ask('list')).runs.length,2)
  }finally{await app.close();await host.fiber.dispose()}
})
