// Usage: node tools/recheck.mjs path/to/solve.mjs path/to/cases.json
// Both artifacts are data. Never import or launch the candidate module.
import { constants } from 'node:fs'
import { open } from 'node:fs/promises'
import { testCases, verifyCode } from '../web/engineering.mjs'

async function asText(path) {
  const file = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  try {
    const stat = await file.stat()
    if (!stat.isFile() || stat.size > 16384) throw Error()
    const buffer = Buffer.alloc(16385)
    const {bytesRead} = await file.read(buffer, 0, buffer.length, 0)
    if (bytesRead !== stat.size) throw Error()
    return new TextDecoder('utf8', {fatal: true}).decode(buffer.subarray(0, bytesRead))
  } finally {
    await file.close()
  }
}

if (process.argv.length !== 4) {
  console.error('用法：node tools/recheck.mjs 路径/solve.mjs 路径/cases.json')
  process.exitCode = 2
} else {
  try {
    const cases = testCases(await asText(process.argv[3]))
    const result = await verifyCode(await asText(process.argv[2]), cases)
    console.log(result.report)
    process.exitCode = result.ok ? 0 : 1
  } catch {
    console.error('无法读取源码或测例，请检查文件、大小和 JSON 格式。')
    process.exitCode = 2
  }
}
