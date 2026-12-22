import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile,stat,writeFile} from 'node:fs/promises'
import {join,basename} from 'node:path'
import {executeWork} from './work.mjs'
import {packages} from '../native/index.mjs'

const base={id:'codex',task:'用户要求',sources:'节选',provider:'test',model:'sample',deep:true,signal:new AbortController().signal}
const pair=['TASK.md','SOURCES.md'].map(file=>({file,name:'read_material',ok:true}))
const draft={name:'save_draft',file:'artifact.md',ok:true}

test('工作目录限制访问，缺少真实的读取回执即使有正文也失败，退出后移除',async()=>{
  let path
  const result=await executeWork(base,async({dir})=>{
    path=dir
    assert.equal((await stat(dir)).mode&0o077,0)
    assert.equal(await readFile(join(dir,'TASK.md'),'utf8'),base.task)
    return {model:base.model,tools:pair.slice(1),text:'假装已经核对'}
  })
  assert.equal(result.text,null)
  assert.equal(result.code,'TOOL_DENIED')
  await assert.rejects(stat(path),{code:'ENOENT'})
})
test('原生写入回执对应的正文必须和文件逐字一致',async()=>{
  for(const text of ['相同','不同']){
    const result=await executeWork({...base,artifact:true},async({dir})=>{
      await writeFile(join(dir,'artifact.md'),'相同',{flag:'wx'})
      return {model:base.model,tools:[...pair,draft],text}
    })
    if(text==='相同'){
      assert.equal(result.text,text)
      assert.equal(result.fingerprints['artifact.md'].length,64)
    }else{
      assert.equal(result.text,null)
      assert.equal(result.code,'TOOL_DENIED')
    }
  }
})

const bin=process.env.DSH_BIN
async function replay(files,finish='stop'){
  const sdk=await packages(bin).load('dsh-llm')
  const opened=[],history=[]
  const fs={resolve:file=>file,readText:async file=>{opened.push(basename(file));return readFile(file,'utf8')}}
  const llm={prepareCall:async config=>({
    config,retryPolicy:{mode:'normal',maxRetries:0},
    async *stream({tools,messages}){
      history.push(messages)
      assert.equal(tools.length,1)
      const list=messages.length===1?files:[]
      for(const [i,file] of list.entries()){
        const block={type:'tool-call',id:'call_'+i,name:'read_material',arguments:JSON.stringify({file})}
        yield {type:'block-start',index:i,blockType:'tool-call'}
        yield {type:'block-end',index:i,block}
      }
      if(!list.length)yield {type:'text-delta',index:0,text:'已核对'}
      yield {type:'usage',usage:{inputTokens:30,cacheReadTokens:3,outputTokens:7}}
      yield {type:'finish',reason:{kind:list.length?'tool-calls':finish}}
    }
  })}
  const res=await executeWork({...base,id:'deepseek',sdk,llm,fs})
  return {res,opened,history}
}
test('DSH 工具调用返回结果经官方消息组装器进入下一步并累计计量',{skip:!bin},async()=>{
  const {res,opened,history}=await replay(pair.map(t=>t.file))
  assert.equal(res.code,null)
  assert.equal(res.input,66)
  assert.equal(res.output,14)
  assert.deepEqual(opened,['TASK.md','SOURCES.md'])
  assert.deepEqual(history[1].slice(-2).map(m=>m.content[0].text),[base.task,base.sources])
})
test('DSH 越界与重复读取直接拒绝，截断结果不能通过',{skip:!bin},async()=>{
  for(const candidate of ['../secret','/Users/unknown','TASK.md']){
    const {res,opened}=await replay(['TASK.md',candidate])
    assert.equal(res.code,'TOOL_DENIED')
    assert.deepEqual(opened,['TASK.md'])
  }
  const {res}=await replay(pair.map(t=>t.file),'max-tokens')
  assert.equal(res.code,'LIMIT')
  assert.equal(res.output,14)
  assert.equal(res.text,null)
})
