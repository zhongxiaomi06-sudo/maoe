// Legacy 003–005 replay server. Production starts with dsh web and native/index.mjs.
import { realpathSync } from 'node:fs'
import { createServer } from 'node:http'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { createDelivery } from './delivery.mjs'
import { loadHarness, installHarnessAgents } from './harness.mjs'
import {assets, createHandler, localChat} from './http.mjs'
import {legacyBin} from './legacy-bin.mjs'
import {labEntry} from './lab-entry.mjs'
import { pathToFileURL } from 'node:url'

const HOST = '127.0.0.1'
export async function startServer({
  port = 4858, dshBin = legacyBin,
  paid = process.env.MAOE_COUNCIL === '1', fixture,
  directory = new URL('./', import.meta.url), infer = localChat,
  deliveryDir = paid && !fixture && port===4858 ? join(homedir(),'.maoe-independent','replay') : null,
} = {}) {
  // A project copy only serves through the authenticated DSH plugin.
  // Keep isolated, ephemeral test servers with injected doubles available.
  const offlineFixture=port===0&&(
    (fixture&&process.env.MAOE_LOCAL!=='1')||(!paid&&!deliveryDir&&infer!==localChat))
  if(!offlineFixture)await labEntry(import.meta.url,'replay')
  if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error('端口无效')
  const harness = await loadHarness(dshBin).catch(() => null)
  const status = {
    host: harness ? 'dsh' : 'node',
    version: harness?.version ?? process.versions.node,
    local: process.env.MAOE_LOCAL === '1',
  }
  const address = p => new URL('http://' + HOST + ':' + p)
  if (harness) {
    const root = new harness.Context()
    try {
      await root.plugin(harness.WebServer, { host: HOST, port })
      const url = address(root.webServer.port)
      let engine
      if (paid) {
        try { engine = await installHarnessAgents(root,harness.load,fixture) }
        catch { console.warn('三方会审插件未就绪，保留本机模式。') }
      }
      if(paid) status.council = Boolean(engine)
      const gate={council:false}
      if(engine&&deliveryDir){
        try{
          gate.delivery=await createDelivery({root,load:harness.load,engine,dir:deliveryDir,isCouncilBusy:()=>gate.council})
          status.delivery=true
        }catch{status.delivery=false;console.warn('DSH 交付服务未就绪，请检查本机依赖和存储权限。')}
      }
      const handler = createHandler(status, url, directory, infer, engine, gate)
      await root.plugin({
        name: 'maoe-preview',
        inject: ['webServer'],
        apply(ctx) {
          for (const path of ['/', ...assets.keys(), '/api/status', '/api/chat', '/api/council', '/api/delivery']) {
            ctx.effect(() => ctx.webServer.register({ kind: 'exact', path, handler }))
          }
          ctx.effect(() => ctx.webServer.registerFallback(handler))
        },
      })
      return { url, status, close: async () => {
        await gate.delivery?.close()
        await root.fiber.dispose()
      } }
    } catch (err) {
      await root.fiber.dispose()
      throw err
    }
  }

  console.warn('未找到可用的 DeepSeek Harness，已降级为 Node.js 本机服务。')
  const server = createServer()
  await new Promise((resolve, reject) => {
    server.once('error', reject)
    server.listen(port, HOST, resolve)
  })
  const url = address(server.address().port)
  server.on('request', createHandler(status, url, directory, infer))
  const close = () => new Promise(resolve => {
    server.close(resolve)
    server.closeAllConnections()
  })
  return { url, status, close }
}

if (process.argv[1] && pathToFileURL(realpathSync(process.argv[1])).href === import.meta.url) {
  try {
    const preview = await startServer({
      port: Number(process.env.PORT ?? 4858), dshBin: legacyBin,
      deliveryDir: process.env.MAOE_DELIVERY_DIR || undefined,
    })
    console.log('MAOE ' + preview.status.host + ' ' + preview.status.version + ' ' + preview.url)
    for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => preview.close())
  } catch {
    console.error('网页服务启动失败，请检查端口设置或占用情况。')
    process.exitCode = 1
  }
}
