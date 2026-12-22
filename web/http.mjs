import {constants} from 'node:fs'
import {open} from 'node:fs/promises'
import {randomUUID} from 'node:crypto'
import {deliberate,validateInput,maxCalls} from './council.mjs'

const MAX_BYTES = 64 * 1024
const chatTasks = new Set(['discuss', 'draft', 'plan', 'edit', 'review'])
export const assets = new Map([
  ['/engineer.html','text/html'],
  ['/engineer.js','text/javascript'],
  ['/engineer.css','text/css'],
  ['/projects.html', 'text/html'],
  ['/projects.js', 'text/javascript'],
  ['/projects.css', 'text/css'],
  ['/speech.html','text/html'],
  ['/speech.js','text/javascript'],
  ['/speech.css','text/css'],
  ['/research.html','text/html'],
  ['/research.js','text/javascript'],
  ['/research.css','text/css'],
  ['/index.html', 'text/html'],
  ['/meeting-proof.json','application/json; charset=utf-8'],
  ['/meeting.js', 'text/javascript'],
  ['/knowledge.js', 'text/javascript'],
  ['/deliver.js', 'text/javascript'],
  ['/deliver.css', 'text/css'],
  ['/app.js', 'text/javascript'],
  ['/orchestrate.js', 'text/javascript'],
  ['/workspace.js', 'text/javascript'],
  ['/icons.js', 'text/javascript'],
  ['/style.css', 'text/css'],
  ['/landscape.svg', 'image/svg+xml'],
  ['/logo.svg', 'image/svg+xml'],
])
const headers = {
  'Cache-Control': 'no-store',
  'Content-Security-Policy': [
    "default-src 'none'", "script-src 'self'", "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:", "font-src 'self'", "connect-src 'self'",
    "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'",
  ].join('; '),
  'X-Frame-Options': 'DENY',
  'X-Content-Type-Options': 'nosniff',
  'Cross-Origin-Resource-Policy': 'same-origin',
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Referrer-Policy': 'no-referrer',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
}

function send(res, status, payload, type = 'application/json') {
  const body = type === 'application/json' ? JSON.stringify(payload) : payload
  res.writeHead(status, { ...headers, 'Content-Type': type + '; charset=utf-8' })
  res.end(body)
}

async function readChat(req) {
  const chunks = []
  let size = 0
  for await (const chunk of req.iterator({ destroyOnReturn: false })) {
    size += chunk.length
    if (size > MAX_BYTES) return null
    chunks.push(chunk)
  }
  const payload = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)))
  if (!Array.isArray(payload?.messages) || !payload.messages.length ||
      Object.keys(payload).some(key => key !== 'messages' && key !== 'task') ||
      (Object.hasOwn(payload, 'task') && !chatTasks.has(payload.task)) ||
      !payload.messages.every(m =>
        (m?.role === 'user' || m?.role === 'assistant') &&
        typeof m.content === 'string' && m.content.trim() && Object.keys(m).length === 2
      )) throw new Error('invalid input')
  return { messages: payload.messages, task: payload.task ?? 'edit' }
}

export function createHandler(status, origin, directory, infer, engine, gate={}, prefix='') {
  const tickets = new Map()
  let active = false
  let busy = false
  return async (req, res) => {
    const fail = (code, error) => send(res, code, { error })
    if(!req.url.split('?')[0].startsWith(prefix+'/'))return fail(404,'不存在')
    const path = req.url.split('?')[0].slice(prefix.length)
    const from = req.headers.origin
    if (req.headers.host !== origin.host || (from !== undefined && from !== origin.origin) ||
        ['cross-site', 'same-site'].includes(req.headers['sec-fetch-site'])) {
      return fail(403, '仅允许本机同源访问')
    }

    if (path === '/api/engineer' || path === '/api/delivery' || path === '/api/research' || path === '/api/projects' || path === '/api/cards' || path === '/api/intake' || path === '/api/speech' || path === '/api/media') {
      const service=path.slice(5)
      if(!gate[service])return fail(503,'OFFLINE')
      if(req.method!=='POST'||from!==origin.origin||req.headers['x-maoe-request']!==service)return fail(403,'ORIGIN')
      if(req.headers['content-type']!=='application/json')return fail(415,'INPUT')
      const chunks=[]
      let size=0,value
      req.setTimeout(10000,()=>req.destroy())
      try{
        for await(const chunk of req.iterator({destroyOnReturn:false})){
          size+=chunk.length
          if(size>(service==='media'?2_801_024:32000))return fail(413,'INPUT')
          chunks.push(chunk)
        }
        value=JSON.parse(new TextDecoder('utf8',{fatal:true}).decode(Buffer.concat(chunks)))
      }catch{return fail(400,'INPUT')}
      finally{req.setTimeout(0)}
      try{
        if(service==='speech'){
          if(!value||typeof value!=='object'||Array.isArray(value)||Object.hasOwn(value,'sign'))return fail(400,'INPUT')
          value.sign=req.headers['x-maoe-voice-sign']
        }
        return send(res,200,await gate[service].request(value))
      }catch(err){
        if(service==='engineer'){
          const code=/^[A-Z_]{2,40}$/.test(err?.code)?err.code:'UNAVAILABLE'
          return fail(['BUSY','STALE','CHANGED'].includes(code)?409:400,code)
        }
        if(service==='intake'){
          const code=['INPUT','STALE','CHANGED','PARKED','SENSITIVE','BUSY','SCOPE'].includes(err?.code)?err.code:'UNAVAILABLE'
          return fail(['STALE','BUSY'].includes(code)?409:400,code)
        }
        const code=['BUSY','STALE','CHANGED','INPUT','SENSITIVE','MISSING','OFFLINE','ROUTES','DEPENDENCY',
          'CLOSED','UNBOUND','CLI','ADAPTER','INVENTORY','APPROVAL','MISSING_KEY','AUTH','QUOTA','PENDING','UNCERTAIN','PROTOCOL','RATE_LIMIT','NETWORK','TIMEOUT','UNAVAILABLE'].includes(err?.code)?err.code:'STORAGE'
        return fail(['BUSY','STALE'].includes(code)?409:400,code)
      }
    }
    if (path === '/api/council') {
      if (!engine) return fail(503, '未启动 Harness 模型插件')
      if (req.headers['x-maoe-request'] !== 'council') return fail(403,'请从项目会审入口操作')
      if (req.method==='GET') {
        const ticket=randomUUID()
        for(const [id,end] of tickets)if(end<=Date.now()||tickets.size>=20)tickets.delete(id)
        tickets.set(ticket,Date.now()+300000)
        return send(res,200,{ticket,profiles:engine.profiles,limit:maxCalls})
      }
      if(req.method!=='POST'||from!==origin.origin) return fail(403,'请从本机空间发起')
      if(req.headers['content-type']!=='application/json') return fail(415,'需要 JSON')
      const id=req.headers['x-maoe-ticket']
      if(!(tickets.get(id)>Date.now())||!tickets.delete(id))return fail(409,'确认已过期，请重新预览')
      if(active||gate.engineer?.busy()||gate.cards?.writing()||gate.projects?.busy()||gate.delivery?.busy()||gate.research?.busy())return fail(429,'已有会审或交付进行中')
      if(!engine.profiles.every(p=>p.ready))return fail(503,'三方入口未就绪，本次未发出')
      let input
      req.setTimeout(10000,()=>req.destroy())
      try{
        const chunks=[]; let size=0
        for await(const chunk of req.iterator({destroyOnReturn:false})){
          size+=chunk.length
          if(size>24000)return fail(413,'只支持一段文字')
          chunks.push(chunk)
        }
        input=JSON.parse(new TextDecoder('utf8',{fatal:true}).decode(Buffer.concat(chunks)))
        if(!validateInput(input))throw Error()
      }catch{return fail(400,'请提供原文和审阅要求')}
      finally{req.setTimeout(0)}
      if(active||gate.engineer?.busy()||gate.cards?.writing()||gate.projects?.busy()||gate.delivery?.busy()||gate.research?.busy())return fail(429,'已有会审或交付进行中')
      active=gate.council=true
      const ac=new AbortController()
      res.on('close',()=>ac.abort())
      res.writeHead(200, {...headers,'Content-Type':'application/x-ndjson; charset=utf-8'})
      function emit(line){ if(!res.destroyed)res.write(JSON.stringify(line)+'\n') }
      try{await deliberate(engine,input,ac.signal,emit)}
      catch{emit({event:'error',error:'会审中止，请核对已返回的记录。'})}
      finally{active=gate.council=false;res.end()}
      return
    }
    if (path === '/api/chat') {
      if (req.method !== 'POST') return fail(405, '仅支持 POST 请求')
      if (from !== origin.origin) return fail(403, '请求来源无效')
      if (!status.local) return fail(503, '尚未启用本机推理')
      if (!/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(req.headers['content-type'] ?? '')) {
        return fail(415, '请发送 JSON')
      }
      if (busy) return fail(429, '上次回答尚未完成')
      let payload
      req.setTimeout(10_000, () => req.destroy())
      try {
        if (!(Number(req.headers['content-length']) > MAX_BYTES)) payload = await readChat(req)
      } catch {
        return fail(400, '消息格式有误')
      } finally {
        req.setTimeout(0)
      }
      if (!payload) {
        res.setHeader('Connection', 'close')
        return fail(413, '消息过长，请缩短后重试')
      }
      if (busy) return fail(429, '上次回答尚未完成')
      busy = true
      try {
        const { text, tokens, ms } = await infer(payload.messages, payload.task)
        if (typeof text !== 'string' || !text.trim() || !Number.isSafeInteger(tokens) ||
            tokens < 0 || !Number.isFinite(ms) || ms < 0) throw new Error('invalid reply')
        return send(res, 200, { text, tokens, ms })
      } catch (error) {
        const code = [400, 413, 429, 503, 504].includes(error?.status) ? error.status : 502
        return fail(code, '本机模型暂时无法回答，请稍后重试')
      } finally {
        busy = false
      }
    }
    if (req.method !== 'GET') return fail(405, '仅支持 GET 请求')
    if (path === '/api/status') return send(res, 200, status)
    if (path === '/api/billing' && gate.billing && req.headers['x-maoe-request']==='billing'){
      try{return send(res,200,await gate.billing())}catch{return fail(503,'UNAVAILABLE')}
    }
    const file = path === '/' ? '/index.html' : path
    if (!assets.has(file)) return fail(404, '页面不存在')
    try {
      const handle = await open(new URL(file.slice(1), directory), constants.O_RDONLY | constants.O_NOFOLLOW)
      try {
        const body=await handle.readFile()
        if(path==='/research.html'||path==='/speech.html'||path==='/engineer.html'){
          // The official owner-only DSH panel is the sole embedding origin.
          res.writeHead(200,{...headers,'Content-Type':'text/html; charset=utf-8',
            'X-Frame-Options':'SAMEORIGIN',
            'Content-Security-Policy':headers['Content-Security-Policy'].replace("frame-ancestors 'none'","frame-ancestors 'self'")+
              (path==='/speech.html'?'; media-src blob:':'')})
          return res.end(body)
        }
        return send(res, 200, body, assets.get(file))
      } finally {
        await handle.close()
      }
    } catch {
      if (!res.headersSent) fail(404, '文件不可用')
    }
  }
}


export async function localChat(messages, task) {
  const { chat } = await import('./local.mjs')
  return chat(messages, task)
}
