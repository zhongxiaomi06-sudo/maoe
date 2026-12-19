import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';

const script = readFileSync(new URL('./orchestrate.js',import.meta.url),'utf8');
function setup(outputs=[]) {
  const calls=[];
  const fetch=async(url, options)=>{
    assert.equal(url,'./api/chat');
    const {task,messages}=JSON.parse(options.body);
    calls.push([task,messages[0].content]);
    const text=outputs.shift();
    return {ok:!!text,json:async()=>({text,tokens:11,ms:12})};
  };
  const window={};
  vm.runInNewContext(script,{window,TextEncoder,fetch});
  const c=window.collab;
  const p=c.project('项目','仅本项目的材料');
  const run=(kind,local=true)=>c.run(p,kind,'请修改',0,local,undefined,()=>{});
  return {calls,p,c,run};
}
function contract(e){
  for(const field of ['body','basis','open','next','action','who'])assert.ok(e[field]?.trim(),field);
}
test('all replies must include evidence, uncertainty, owner and action',async()=>{
  const {p,c,run,calls}=setup();
  assert.throws(()=>c.reply('正文','依据','','下一步','act'));
  contract(p.events[0]);
  for(const kind of ['plan','review','manual','discuss','edit','draft','hand']){
    contract((await run(kind,false)).event);
  }
  assert.equal(calls.length,0);
});
test('review precedes edit; output remains pending and other projects stay private',async()=>{
  const {c,p,run,calls}=setup(['保留重要条件','新稿 19']);
  const other=c.project('其他项目','另一项目的隐私');
  p.notes.push({name:'附件',body:'本项目资料'});
  const {event,pending}=await run('edit');
  contract(event);
  assert.equal(p.versions.length,1);
  assert.equal(c.current(p)[0].text,p.source);
  assert.deepEqual(calls.map(([task])=>task),['review','edit']);
  assert.ok(!calls[0][1].includes('保留重要条件'));
  assert.ok(calls[1][1].includes('保留重要条件'));
  assert.ok(calls.every(([,s])=>s.includes('本项目资料')&&!s.includes(other.source)));
  assert.equal(event.usage.length,2);
  assert.equal(pending.doc[0].text,'新稿 19');
  assert.match(pending.warning,/新增数字 19/);
});
test('private hand edits and rejected proposals do not enter later prompts', async()=>{
  const {p,c,calls,run}=setup(['改后仍需确认']);
  const discarded=await c.run(p,'manual','不应发送的私密改动',0,false);
  p.events.push({...discarded.event,discarded:true});
  await run('discuss');
  assert.ok(!calls[0][1].includes('不应发送的私密改动'));
});
test('failed second call cannot publish or modify the original',async()=>{
  const {p,run}=setup(['审阅意见']);
  const before=JSON.stringify(p);
  await assert.rejects(run('deliver'));
  assert.equal(JSON.stringify(p),before);
});
test('finished text is independently checked; assessment does not rewrite it',async()=>{
  const {p,run,calls}=setup(['邀请正文','待核实地点']);
  const {pending,event}=await run('deliver');
  assert.deepEqual(calls.map(([task])=>task),['discuss','review']);
  assert.ok(calls[1][1].includes('邀请正文'));
  assert.ok(pending.warning.includes('待核实地点'));
  assert.equal(pending.doc[3].text,'邀请正文');
  assert.equal(p.versions[0].doc.length,3);
  contract(event);
});
