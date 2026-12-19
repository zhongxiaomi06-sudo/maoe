// The model describes data only. No model-supplied markup or JavaScript is embedded.
import {createHash, randomUUID} from 'node:crypto'

function tracker(id, blueprint){
  const $=x=>document.getElementById(x)
  const el=(tag,content)=>{const n=document.createElement(tag);n.textContent=content;return n}
  const key='maoe-list-'+id
  document.title=$('title').textContent=blueprint.title
  $('about').textContent=blueprint.purpose
  const fields=blueprint.fields.map(({label,type},i)=>{
    const wrapper=el('label',label)
    const input=document.createElement('input')
    input.type=type
    if(type==='number')input.step='any'
    input.maxLength=200
    input.required=i===0
    wrapper.append(input)
    $('fields').append(wrapper)
    return input
  })
  let entries=[]
  try{
    const existing=JSON.parse(localStorage.getItem(key)||'[]')
    if(!Array.isArray(existing)||!existing.every(x=>x && typeof x.done==='boolean' &&
      Array.isArray(x.values)&&x.values.length===fields.length&&x.values.every(v=>typeof v==='string')))throw Error()
    entries=existing
  }catch{
    $('note').textContent='暂时无法载入本机数据，请勿清理浏览器。'
    $('backup').disabled=$('add').disabled=true
  }
  function persist(next) {
    try{localStorage.setItem(key,JSON.stringify(next))}
    catch{$('note').textContent='浏览器不允许保存，修改未写入。';return false}
    entries=next;paint(); return true
  }
  function paint(){
    $('list').replaceChildren()
    const needle=$('search').value.trim().toLowerCase()
    const shown=entries.filter(x=>x.values.join(' ').toLowerCase().includes(needle)&&(!$('open').checked||!x.done))
    $('count').textContent=entries.length+' 条记录 · '+entries.filter(x=>x.done).length+' 条已完成'
    for(const x of shown){
      const row=el('article','')
      const toggle=el('button',x.done?'已完成':'标记完成')
      toggle.className=x.done?'done':''
      toggle.onclick=()=>persist(entries.map(r=>r===x?{...x,done:!x.done}:r))
      const detail=el('section','')
      detail.append(el('strong',x.values[0]))
      x.values.slice(1).forEach((v,i)=>{if(v)detail.append(el('p',blueprint.fields[i+1].label+'　'+v))})
      const del=el('button','删除')
      del.className='del'
      del.onclick=()=>{if(confirm('删除这条记录？'))persist(entries.filter(r=>r!==x))}
      row.append(toggle,detail,del);$('list').append(row)
    }
    if(!shown.length)$('list').append(el('p',entries.length?'没有匹配的记录':'从上面添加第一条记录。'))
  }
  $('form').onsubmit=e=>{
    e.preventDefault()
    if($('add').disabled)return
    const values=fields.map(n=>n.value.trim())
    if(!values[0])return
    if(persist([{values,done:false},...entries])){$('form').reset();$('search').value='';paint();fields[0].focus()}
  }
  $('open').onchange=$('search').oninput=paint
  $('backup').onclick=()=>{
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify({blueprint,entries},null,2)],{type:'application/json'}))
    a.download='records.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
  }
  paint()
}

export function buildKit(text){
  const data=JSON.parse(text.trim().replace(/^```(?:json)?\s*/i,'').replace(/\s*```$/,''))
  const valid=(s,n)=>typeof s==='string'&&s.trim()&&s.length<=n&&!/[<>\p{Cc}\p{Bidi_Control}]/u.test(s)
  if(!valid(data?.title,36)||!valid(data.purpose,120)||!Array.isArray(data.fields)||
    Object.keys(data).length!==3||
    data.fields.length<2||data.fields.length>6||data.fields[0]?.type!=='text'||
    !data.fields.every(f=>valid(f?.label,20)&&['text','number','date'].includes(f.type)&&Object.keys(f).length===2)||
    new Set(data.fields.map(f=>f.label.trim())).size!==data.fields.length)throw Error('invalid schema')
  const blueprint={title:data.title,purpose:data.purpose,fields:data.fields.map(({label,type})=>({label,type}))}
  const script=`(${tracker.toString()})(${JSON.stringify(randomUUID())},${JSON.stringify(blueprint)})`.replace(/\r\n?/g,'\n')
  const hash=createHash('sha256').update(script).digest('base64')
  const html=`<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-${hash}'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<title>离线记录本</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:6vh 22px;max-width:840px;font:15px/1.65 system-ui;color:#182d2c;background:#f6f7f3}
header,article,nav{display:flex;align-items:center;gap:14px}header,nav{justify-content:space-between;flex-wrap:wrap}
header>div,#fields label,article section{min-width:0;overflow-wrap:anywhere}
small{letter-spacing:.12em;color:#146955}h1{font-size:34px;margin:3px 0 0}p{color:#65736e;margin:5px 0;overflow-wrap:anywhere}
input,button{font:inherit;border:1px solid #dfe4df;border-radius:9px;padding:9px;background:white;max-width:100%}
button{cursor:pointer;font-size:14px;white-space:nowrap;color:#116457}#add,.done{background:#126956;color:white;padding:9px 18px}
form{background:white;padding:22px;border:1px solid #e3e9e4;border-radius:15px;margin:25px 0}
#fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,185px),1fr));gap:14px;margin-bottom:18px}
#fields input{display:block;width:100%;margin-top:4px}section{flex:1;overflow-wrap:anywhere}article{padding:20px 0;border-bottom:1px solid #dfe2de}
.del{background:none;color:#79554c;border:none}footer{margin-top:40px;color:#61726e;font-size:13px}
</style>
<header><div><small>MAOE　/　个人记录</small><h1 id="title"></h1></div><button id="backup">导出数据</button></header>
<p id="about"></p><form id="form"><div id="fields"></div><button id="add">添加记录</button></form>
<nav><strong id="count"></strong><input id="search" type="search" placeholder="搜索记录"><label><input type="checkbox" id="open"> 只看待办</label></nav>
<main id="list"></main><footer id="note">仅保存在当前浏览器和文件地址。请定期导出，移动文件前先备份。</footer>
<script>${script}</script></html>`
  return {ok:true,report:'已校验 '+blueprint.fields.length+' 个字段和类型，用本机模板生成离线工具。请下载后试录一条。',
    files:[{name:'index.html',content:html},{name:'fields.json',content:JSON.stringify(blueprint,null,2)}]}
}
