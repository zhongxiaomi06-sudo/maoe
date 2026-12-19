import {legacyBin} from './legacy-bin.mjs'
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { mkdtemp, rmdir, symlink, unlink, writeFile } from 'node:fs/promises'
import { request } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { pathToFileURL } from 'node:url'
import { startServer } from './server.mjs'

const messages = [{ role: 'user', content: '给一个例子' }]
const dsh = legacyBin

function ask({ url }, path, { method = 'GET', headers = {}, body } = {}) {
  return new Promise((resolve, reject) => {
    const req = request({ hostname: url.hostname, port: url.port, path, method, headers }, res => {
      let text = ''
      res.setEncoding('utf8')
      res.on('data', part => { text += part })
      res.on('end', () => resolve({ code: res.statusCode, headers: res.headers, text }))
    })
    req.on('error', reject)
    req.end(body)
  })
}

function post(server, payload, headers = {}) {
  return ask(server, '/api/chat', {
    method: 'POST',
    headers: { Origin: server.url.origin, 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify(payload),
  })
}

async function preview(t, name, local, infer) {
  const folder = await mkdtemp(join(tmpdir(), 'maoe-preview-'))
  const index = join(folder, 'index.html')
  const workspace = join(folder, 'workspace.js')
  const link = join(folder, 'app.js')
  await writeFile(index, '<h1>MAOE</h1>')
  await writeFile(workspace, '// workspace')
  await symlink(index, link)
  const before = process.env.MAOE_LOCAL
  process.env.MAOE_LOCAL = local ? '1' : '0'
  t.after(async () => {
    if (before === undefined) delete process.env.MAOE_LOCAL
    else process.env.MAOE_LOCAL = before
    await unlink(link)
    await unlink(index)
    await unlink(workspace)
    await rmdir(folder)
  })
  return startServer({
    port: 0, directory: pathToFileURL(folder + '/'),
    dshBin: name === 'dsh' ? dsh : join(folder, 'missing'), infer,
  })
}

for (const name of ['dsh', 'node']) {
  const skip = name === 'dsh' && !existsSync(dsh)
  test(name + ' | fixed routes, no local inference by default, releases port', { skip }, async t => {
    const server = await preview(t, name, false, () => assert.fail('disabled inference'))
    try {
      const home = await ask(server, '/')
      assert.equal(home.code, 200)
      assert.equal(home.text, '<h1>MAOE</h1>')
      assert.match(home.headers['content-security-policy'], /script-src 'self';/)
      assert.equal(home.headers['cross-origin-resource-policy'], 'same-origin')
      assert.equal((await ask(server, '/index.html?v=1')).text, home.text)
      const workspace = await ask(server, '/workspace.js')
      assert.match(workspace.headers['content-type'], /text\/javascript/)
      assert.equal(workspace.text, '// workspace')
      const status = JSON.parse((await ask(server, '/api/status')).text)
      assert.deepEqual(status, { host: name, version: server.status.version, local: false })
      assert.ok(status.version)
      for (const path of ['/app.js', '/../index.html', '/%2e%2e/index.html', '/server.mjs',
        '/local.mjs', '/.env', '/.maoe/runs/', '/evidence.js']) {
        assert.equal((await ask(server, path)).code, 404, path)
      }
      for (const headers of [{ Host: 'evil.invalid' }, { Origin: 'https://evil.invalid' },
        { 'Sec-Fetch-Site': 'cross-site' }]) {
        assert.equal((await ask(server, '/api/status', { headers })).code, 403)
      }
      assert.equal((await post(server, { messages })).code, 503)
    } finally {
      await server.close()
    }
    await assert.rejects(ask(server, '/api/status'))
  })

  test(name + ' | chat validates origin, size and roles, redacts errors', { skip }, async t => {
    let calls = 0
    const response = { text: '示例', tokens: 20, ms: 91 }
    const tasks = []
    const server = await preview(t, name, true, async (input, task) => {
      calls++
      tasks.push(task)
      assert.deepEqual(input, messages)
      if (calls === 2) throw Object.assign(new Error('private details'), { status: 504 })
      return { ...response, hidden: 'private details' }
    })
    try {
      assert.equal(JSON.parse((await ask(server, '/api/status')).text).local, true)
      assert.equal((await ask(server, '/api/chat')).code, 405)
      assert.equal((await ask(server, '/api/chat', { method: 'POST' })).code, 403)
      assert.equal((await post(server, { messages }, { Origin: 'null' })).code, 403)
      assert.equal((await post(server, { messages }, { 'Content-Type': 'text/plain' })).code, 415)
      assert.equal((await post(server, { messages: 'x'.repeat(65536) })).code, 413)
      for (const payload of [null, { messages: [] }, { messages, tools: [] },
        { messages, task: 'exec' }, { messages, task: null }, { messages, task: ['edit'] },
        { messages, task: 'edit', model: 'extra' },
        { messages: [{ role: 'system', content: 'secret' }] }]) {
        assert.equal((await post(server, payload)).code, 400)
      }
      assert.equal(calls, 0)
      assert.deepEqual(JSON.parse((await post(server, { messages })).text), response)
      const failed = await post(server, { messages })
      assert.equal(failed.code, 504)
      assert.doesNotMatch(failed.text, /private details/)
      assert.ok(JSON.parse(failed.text).error)
      assert.equal(calls, 2)
      const allowed = ['discuss', 'draft', 'plan', 'edit', 'review']
      for (const task of allowed) {
        assert.deepEqual(JSON.parse((await post(server, { messages, task })).text), response)
      }
      assert.deepEqual(tasks, ['edit', 'edit', ...allowed])
    } finally {
      await server.close()
    }
  })
}
