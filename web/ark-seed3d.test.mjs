import {test} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {mkdtemp, readFile, readdir, rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {submitObject, queryObject, downloadObject} from './ark-seed3d.mjs'

const endpoint = 'https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks'
const id = 'cgt-20261221000000-test'
const png = Buffer.from('89504e470d0a1a0a000000000000', 'hex')
const asset = 'https://ark-test.tos-cn-beijing.volces.com/a.zip?sig=private'
const reply = body => async () => Response.json(body)
const fault = code => err => err.message === code && err.code === code

test('Seed3D sends one inline low-poly request and sanitizes ambiguous failures', async () => {
  let calls = 0
  const request = async (url, options) => {
    calls++
    assert.equal(url, endpoint)
    assert.equal(options.method, 'POST')
    assert.equal(options.redirect, 'error')
    assert.ok(options.signal instanceof AbortSignal)
    const body = JSON.parse(options.body)
    assert.equal(body.model, 'doubao-seed3d-2-0-260328')
    assert.deepEqual(body.content, [
      {type:'text',text:'--subdivisionlevel low --fileformat glb'},
      {type:'image_url',image_url:{url:'data:image/png;base64,' + png.toString('base64')}},
    ])
    return Response.json({id})
  }
  assert.equal(await submitObject(request, png), id)
  await assert.rejects(submitObject(request, Buffer.from('not image')), fault('INVALID_IMAGE'))
  await assert.rejects(submitObject(async () => { calls++; throw Error(asset) }, png), fault('NETWORK'))
  assert.equal(calls, 2)
  await assert.rejects(submitObject(reply({id:'cgt-../../evil'}), png), fault('INVALID_TASK'))
  await assert.rejects(submitObject(async () => new Response(asset, {status:403}), png), fault('FORBIDDEN'))
  for(const code of ['AccessDenied','UnknownPrivateValue']){
    const denied=async()=>Response.json({error:{code,message:asset}},{status:403})
    await assert.rejects(submitObject(denied,png),fault(code==='AccessDenied'?'DENIED_ACCESSDENIED':'FORBIDDEN'))
  }
})

test('polling checks task identity and never follows untrusted links', async () => {
  await assert.rejects(queryObject(null,'cgt-evil?a=b'),fault('INVALID_TASK'))
  assert.deepEqual(await queryObject(async (url, options) => {
    assert.equal(url, endpoint + '/' + id)
    assert.equal(options.method, 'GET')
    return Response.json({id,status:'running'})
  },id), {status:'pending'})
  for (const status of ['failed','cancelled']) {
    const result = await queryObject(reply({id,status,error:{message:asset}}), id)
    assert.equal(result.status, 'failed')
    assert.ok(!JSON.stringify(result).includes('private'))
  }
  const ok = {id,status:'succeeded',content:{file_url:asset}}
  assert.deepEqual(await queryObject(reply(ok),id),{status:'succeeded',url:asset})
  await assert.rejects(queryObject(reply({...ok,id:'cgt-other'}),id),fault('PROTOCOL'))
  for (const url of ['http://127.0.0.1/', asset.replace('.com/','.com.evil/'),asset.replace('ark-test','a@b')]) {
    await assert.rejects(queryObject(reply({...ok,content:{file_url:url}}),id), fault('INVALID_ASSET_HOST'))
  }
})

function glb(extra = {}) {
  let json = JSON.stringify({
    asset:{version:'2.0'}, buffers:[{byteLength:36}], bufferViews:[{buffer:0,byteLength:36}],
    accessors:[{bufferView:0, type:'VEC3', componentType:5126, count:3}],
    meshes:[{primitives:[{attributes:{POSITION:0}}]}], ...extra,
  })
  json = json.padEnd(Math.ceil(json.length / 4) * 4, ' ')
  const out = Buffer.alloc(28 + json.length + 36)
  ;[0x46546c67,2,out.length,json.length,0x4e4f534a].forEach((n,i) => out.writeUInt32LE(n,i*4))
  out.write(json,20)
  out.writeUInt32LE(36,20+json.length)
  out.writeUInt32LE(0x004e4942,24+json.length)
  return out
}
function archive(name, bytes) {
  const python = existsSync('/opt/homebrew/bin/python3') ? '/opt/homebrew/bin/python3' : '/usr/bin/python3'
  return execFileSync(python,['-I','-B','-S','-c',
    'import sys,zipfile,io\nb=io.BytesIO()\nwith zipfile.ZipFile(b,"w",8) as z: z.writestr(sys.argv[1],sys.stdin.buffer.read())\nsys.stdout.buffer.write(b.getvalue())',
    name],{input:bytes, env:{}})
}

test('anonymous bounded download, safe ZIP extraction and exclusive publish', async t => {
  const dir = await mkdtemp(join(tmpdir(),'maoe-obj-'))
  t.after(() => rm(dir,{recursive:true,force:true}))
  const dest = join(dir, 'model.glb')
  let data = archive('assets/object.glb',glb())
  t.mock.method(globalThis,'fetch',async (url, options) => {
    assert.equal(url,asset)
    assert.equal(options.headers,undefined)
    assert.equal(options.credentials,'omit')
    assert.equal(options.redirect,'error')
    return new Response(data)
  })
  await downloadObject(asset,dest)
  assert.deepEqual(await readFile(dest),glb())
  data = glb({asset:{version:'2.0', generator:'different'}})
  await assert.rejects(downloadObject(asset,dest),fault('EXISTS'))
  assert.deepEqual(await readFile(dest),glb())
  data = archive('../object.glb',glb())
  await assert.rejects(downloadObject(asset,dest),fault('INVALID_ARCHIVE'))
  data = glb({images:[{uri:'https://untrusted.test/'}]})
  await assert.rejects(downloadObject(asset,dest),fault('INVALID_GLB'))
  data = glb().subarray(0,55)
  await assert.rejects(downloadObject(asset,dest),fault('INVALID_GLB'))
  assert.deepEqual(await readdir(dir),['model.glb'])
})

test('declared oversized result and invalid destination are rejected',async t => {
  t.mock.method(globalThis,'fetch',async () => new Response(null,{headers:{'content-length': '999999999'}}))
  await assert.rejects(downloadObject(asset,'file.glb'),fault('LIMIT'))
  await assert.rejects(downloadObject(asset,'file.py'),fault('INVALID_FILENAME'))
})
