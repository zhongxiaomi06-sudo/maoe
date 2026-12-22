// Seed3D 2.0 uses the content generation API, not Ark CLI's 3.0 protocol.
// The caller owns authentication, submission journaling and poll scheduling.
// Never forward a bearer token to the result host, or log a signed URL.
import {execFile} from 'node:child_process'
import {randomUUID} from 'node:crypto'
import {existsSync} from 'node:fs'
import {link, open, unlink} from 'node:fs/promises'
import {basename, dirname, join} from 'node:path'

const tasks = 'https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks'
const model = 'doubao-seed3d-2-0-260328'
const limit = 96 * 1024 * 1024
const python = existsSync('/opt/homebrew/bin/python3') ? '/opt/homebrew/bin/python3' : '/usr/bin/python3'
class Fault extends Error {
  constructor(code) { super(code); this.code = code }
}
function check(ok, code = 'PROTOCOL') {
  if (!ok) throw new Fault(code)
}
function taskId(id) {
  check(typeof id === 'string' && /^cgt-[a-zA-Z0-9_-]{1,100}$/.test(id), 'INVALID_TASK')
  return id
}
function assetUrl(value) {
  check(typeof value === 'string' && value.length <= 8192 &&
    /^https:\/\/[a-z0-9-]{1,63}\.tos(?:-s3)?-cn-beijing\.volces\.com\/[^\s\\#]+$/.test(value),
    'INVALID_ASSET_HOST')
  return value
}

async function fetchBytes(request, url, options, max, ms) {
  const signal = AbortSignal.timeout(ms)
  try {
    const res = await request(url, {...options, signal, redirect: 'error'})
    check(!res.redirected)
    if (res.status !== 200 && res.status !== 201 && res.status !== 202) {
      if(res.status===403 && url===tasks && options.method==='POST'){
        let code,reader
        try{
          reader=res.body.getReader()
          const data=await reader.read()
          if(data.value?.length<=8192)code=JSON.parse(Buffer.from(data.value).toString()).error?.code
        }catch{}finally{await reader?.cancel().catch(()=>{})}
        // Keep only a provider error category. Never retain raw messages or request IDs.
        if(['AccessDenied','OperationDenied.PermissionDenied','OperationDenied.ServiceNotOpen',
          'AccountOverdueError','OperationDenied.ServiceOverdue'].includes(code)){
          throw new Fault('DENIED_'+code.replaceAll('.','_').toUpperCase())
        }
        throw new Fault('FORBIDDEN')
      }
      await res.body?.cancel()
      throw new Fault(({401:'AUTH',403:'FORBIDDEN',402:'QUOTA',429:'RATE_LIMIT'})[res.status] ?? 'HTTP_ERROR')
    }
    if (Number(res.headers.get('content-length') ?? 0) > max) {
      await res.body?.cancel()
      throw new Fault('LIMIT')
    }
    const chunks = []
    let size = 0
    for await (const chunk of res.body) {
      size += chunk.length
      check(size <= max, 'LIMIT')
      chunks.push(chunk)
    }
    return Buffer.concat(chunks, size)
  } catch (err) {
    if (err instanceof Fault) throw err
    throw new Fault(signal.aborted ? 'TIMEOUT' : 'NETWORK')
  }
}

async function api(request, suffix, options) {
  const raw = await fetchBytes(request, tasks + suffix, options, 128 * 1024, 45_000)
  try { return JSON.parse(raw.toString('utf8')) }
  catch { throw new Fault('PROTOCOL') }
}

export async function submitObject(request, imageBuffer) {
  check(Buffer.isBuffer(imageBuffer) && imageBuffer.length > 12 &&
    imageBuffer.length < 30 * 1024 * 1024, 'INVALID_IMAGE')
  const type = imageBuffer.subarray(0,8).toString('hex') === '89504e470d0a1a0a' ? 'png' :
    imageBuffer.subarray(0,3).toString('hex') === 'ffd8ff' ? 'jpeg' : null
  check(type, 'INVALID_IMAGE')
  const url = 'data:image/' + type + ';base64,' + imageBuffer.toString('base64')
  const job = await api(request, '', {
    method: 'POST', headers: {'content-type':'application/json'},
    body: JSON.stringify({model, content: [
      {type:'text', text:'--subdivisionlevel low --fileformat glb'},
      {type:'image_url', image_url:{url}},
    ]}),
  })
  return taskId(job?.id)
}

export async function queryObject(request, id) {
  const job = await api(request, '/' + taskId(id), {method:'GET'})
  check(job?.id === id && (!job.model || job.model === model))
  switch (job.status) {
    case 'queued':
    case 'running': return {status:'pending'}
    case 'cancelled': return {status:'failed', code:'CANCELLED'}
    case 'failed': return {status:'failed', code:'GENERATION_FAILED'}
    case 'succeeded': {
      const usage = job.usage?.total_tokens
      return {status:'succeeded', url:assetUrl(job.content?.file_url),
        ...(Number.isSafeInteger(usage) && usage > 0 ? {tokens:usage} : {})}
    }
    default: throw new Fault('PROTOCOL')
  }
}

// Consume a single archived GLB in memory. Never use archive names as paths.
// No app environment, user packages, network calls or output files in Python.
const unzip = String.raw`
import io, re, stat, struct, sys, zipfile
limit = int(sys.argv[1])
raw = sys.stdin.buffer.read(limit + 1)
# Bound the central directory before the ZIP parser allocates entries.
end = raw.rfind(b'PK\x05\x06', -65557)
if end < 0 or raw[end-20:end-16] == b'PK\x06\x07':
    raise ValueError()
entries, size, offset, comment = struct.unpack_from('<HIIH', raw, end + 10)
if entries > 8 or size > 65536 or size + offset != end or end + 22 + comment != len(raw):
    raise ValueError()
with zipfile.ZipFile(io.BytesIO(raw)) as z:
    entries = z.infolist()
    if not 1 <= len(entries) <= 8:
        raise ValueError()
    models = []
    for entry in entries:
        name = entry.orig_filename
        if not re.fullmatch(r'(?:[a-zA-Z0-9_-][a-zA-Z0-9_. -]{0,95}/){0,3}[a-zA-Z0-9_-][a-zA-Z0-9_. -]{0,120}/?', name):
            raise ValueError()
        if entry.is_dir():
            continue
        if (not name.lower().endswith('.glb') or entry.flag_bits & 1
            or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
            or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or not 32 <= entry.file_size <= limit):
            raise ValueError()
        models.append(entry)
    if len(models) != 1:
        raise ValueError()
    with z.open(models[0]) as f:
        data = f.read(limit + 1)
        if len(data) != models[0].file_size:
            raise ValueError()
        sys.stdout.buffer.write(data)
`
function unpack(raw) {
  if (raw.readUInt32LE(0) === 0x46546c67) return raw
  check(raw.readUInt32LE(0) === 0x04034b50, 'INVALID_ARCHIVE')
  return new Promise((resolve, reject) => {
    const child = execFile(python, ['-I','-S','-B','-c',unzip,String(limit)],
      {env:{}, timeout:12_000, killSignal:'SIGKILL', maxBuffer:limit, encoding:'buffer'},
      (error, bytes) => error ? reject(new Fault('INVALID_ARCHIVE')) : resolve(bytes))
    child.stdin.on('error', () => reject(new Fault('INVALID_ARCHIVE')))
    child.stdin.end(raw)
  })
}

export function validateGlb(buf) {
  try {
    const u32 = i => buf.readUInt32LE(i)
    const bin = 20 + u32(12)
    check(u32(0) === 0x46546c67 && u32(4) === 2 && u32(8) === buf.length)
    check(u32(16) === 0x4e4f534a && bin <= 8 * 1024 * 1024 && bin % 4 === 0)
    check(u32(bin + 4) === 0x004e4942 && u32(bin) % 4 === 0 && bin + 8 + u32(bin) === buf.length)
    const meta = JSON.parse(new TextDecoder('utf-8', {fatal:true}).decode(buf.subarray(20,bin)),
      (key, value) => {
        check(key !== 'uri' && key !== '__proto__')
        return value
      })
    check(meta.asset.version === '2.0' && meta.buffers.length === 1)
    const size = meta.buffers[0].byteLength
    check(Number.isInteger(size) && size > 0 && size <= u32(bin) && u32(bin) - size < 4)
    for (const view of meta.bufferViews) {
      const start = view.byteOffset ?? 0
      check(view.buffer === 0 && Number.isInteger(start) && start >= 0 &&
        Number.isInteger(view.byteLength) && view.byteLength > 0 && start + view.byteLength <= size)
    }
    check(meta.meshes.some(mesh => mesh.primitives.some(p => {
      const pos = meta.accessors[p.attributes.POSITION]
      return pos?.type === 'VEC3' && pos.count >= 3 && meta.bufferViews[pos.bufferView]
    })))
    for (const img of meta.images ?? []) check(meta.bufferViews[img.bufferView])
  } catch { throw new Fault('INVALID_GLB') }
}

export async function downloadObject(url, destFile) {
  check(typeof destFile === 'string' && /^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,120}\.glb$/i.test(basename(destFile)),
    'INVALID_FILENAME')
  const raw = await fetchBytes(fetch, assetUrl(url), {method:'GET',credentials:'omit'}, limit, 90_000)
  check(raw.length >= 32, 'INVALID_ARCHIVE')
  const bytes = await unpack(raw)
  validateGlb(bytes)
  const temp = join(dirname(destFile), '.' + randomUUID() + '.part')
  let handle
  try {
    handle = await open(temp, 'wx', 0o600)
    await handle.writeFile(bytes)
    await handle.sync()
    await link(temp, destFile)
  } catch (e) { throw new Fault(e.code === 'EEXIST' ? 'EXISTS' : 'WRITE_FAILED') }
  finally {
    if (handle) {
      await handle.close().catch(() => {})
      await unlink(temp).catch(() => {})
    }
  }
}
