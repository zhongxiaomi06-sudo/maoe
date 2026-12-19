import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { copyFile, cp, mkdir, mkdtemp, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { testCases, verifyCode } from './engineering.mjs'

const doubles = [{input: 1, expected: 2}, {input: 3, expected: 6}]
const code = 'function solve(input) { return input * 2 }'
const fence = (language, text) => '```' + language + '\n' + text + '\n```'

test('preview import fails before payment when only the WASM payload is missing', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'maoe-incomplete-'))
  t.after(() => rm(dir, {recursive: true, force: true}))
  const module = join(dir, 'engineering.mjs')
  const packages = join(dir, 'node_modules')
  const installed = name => new URL('./node_modules/' + name, import.meta.url)
  await copyFile(new URL('./engineering.mjs', import.meta.url), module)
  await mkdir(join(packages, '@jitl'), {recursive: true})
  for (const name of ['acorn', 'quickjs-emscripten-core', '@jitl/quickjs-ffi-types']) {
    await symlink(fileURLToPath(installed(name)), join(packages, name), 'dir')
  }
  const variant = '@jitl/quickjs-wasmfile-release-sync'
  await cp(installed(variant), join(packages, variant), {
    recursive: true, filter: path => !path.endsWith('.wasm'),
  })
  await assert.rejects(import(pathToFileURL(module)), {code: 'DEPENDENCY'})
})

test('accept JSON fixtures and one complete code fence, including nested objects and strings', () => {
  const values = [{input: {a: [1, 2]}, expected: null}, {input: '🍐', expected: ['🍐']}]
  for (const t of [JSON.stringify(values), fence('json', JSON.stringify(values))]) {
    assert.deepEqual(testCases(t), values)
  }
  for (const invalid of [
    '[]', '[{}]', 'junk' + JSON.stringify(values), fence('js', JSON.stringify(values)),
    JSON.stringify(Array.from({length: 9}, (_, i) => ({input: i, expected: i}))),
    JSON.stringify([values[0], values[0]]),
    JSON.stringify([values[0], {...values[1], explanation: 'x'}]),
    JSON.stringify([values[0], {input: 'x'}]),
    JSON.stringify([values[0], {input: 'x'.repeat(17000), expected: 1}]),
    '[{"input":1,"expected":1e500},{"input":2,"expected":2}]',
    '[{"input":1,"expected":9007199254740992},{"input":2,"expected":2}]',
    '[{"input":0,"expected":1},{"input":-0,"expected":2}]',
    '[{"input":{"constructor":1},"expected":1},{"input":2,"expected":2}]',
  ]) assert.throws(() => testCases(invalid), { code: 'PROTOCOL' })
})

test('real guest executes once per independent input, object equality ignores key order', async () => {
  const examples = [
    {input: ['乙', '甲'], expected: {first: '乙', sorted: ['乙','甲']}},
    {input: ['中', '中', '国'], expected: {first: '中', sorted: ['中','国']}},
  ]
  const source = fence('javascript', `export function solve(input) {
    if (Math.seen) throw Error("state leaked")
    Math.seen = true
    return {sorted: [...new Set(input)].sort(), first: input[0]}
  }`)
  const result = await verifyCode(source, examples)
  assert.equal(result.ok, true, result.report)
  assert.match(result.report, /2\/2/)
  assert.deepEqual(result.files.map(f => f.name), ['solve.mjs', 'cases.json'])
  assert.match(result.files[0].content, /^export function solve/)
  assert.deepEqual(JSON.parse(result.files[1].content), examples)
  assert.ok(result.files.reduce((n, f) => n + Buffer.byteLength(f.content), 0) < 32768)
})

test('wrong outputs fail with concrete evidence, no downloadable passing bundle', async () => {
  const bad = await verifyCode('const solve = x => x + 1', doubles)
  assert.equal(bad.ok, false)
  assert.match(bad.report, /2.*3.*6.*4/)
  assert.deepEqual(bad.files, [])
  const object = {input: null, expected: null}
  for (const invalid of [null, [], [object], [object, {input: 1, expected: undefined}],
    [object, {input: Infinity, expected: null}], [object, {input: 1, expected: [,]}]]) {
    assert.equal((await verifyCode(code, invalid)).ok, false)
  }
})

test('reject top-level effects, malformed programs and non-JSON lookalikes', async () => {
  for (const src of [
    'not JS', 'function other(input){return input * 2}', 'const solve = 1',
    code + '; throw new Error()', 'async ' + code,
    'function solve(x) { return import("node:fs") }',
    'function solve(x) { return { toJSON(){return x * 2} } }',
    'function solve(x) { JSON.stringify = () => String(x * 2); return 0 }',
    'function solve(x) { return {get secret() {throw 1}} }',
    'function solve(x) { return "a".repeat(20000) }',
  ]) {
    const result = await verifyCode(src, doubles)
    assert.equal(result.ok, false, src)
    assert.deepEqual(result.files, [])
  }
  const nulls = doubles.map(({input}) => ({input, expected: null}))
  for (const expression of ['NaN', 'undefined', 'Infinity', '1n', 'Symbol()', '() => 0']) {
    assert.equal((await verifyCode('const solve = x => ' + expression, nulls)).ok, false)
  }
})

test('guest receives neither host capabilities nor expected results, inputs are immutable', async () => {
  const examples = doubles.map(({input}) => ({input, expected: true}))
  const result = await verifyCode(`function solve(x) {
    return arguments.length === 1 && typeof expected === 'undefined'
      && ['process','require','fetch','Deno','Date','eval','Function','console','WebAssembly','Proxy','Promise']
          .every(name => typeof globalThis[name] === 'undefined')
      && typeof Math.random === 'undefined'
  }`, examples)
  assert.ok(result.ok, result.report)
  const fixtures = doubles.map(({input, expected}) => ({input: [input], expected}))
  const mutating = await verifyCode('function solve(x) {return x[0] *= 2}', fixtures)
  assert.equal(mutating.ok, false)
  assert.equal(fixtures[0].input[0], 1)
})

test('limits stop infinite loops and excessive allocations, a later clean run still passes', {timeout: 12000}, async () => {
  const loop = await verifyCode('function solve(x) { while (true) {} }', doubles)
  assert.equal(loop.ok, false)
  assert.match(loop.report, /超时|时限/)
  const bomb = await verifyCode('function solve(x) { return "x".repeat(50000000).length ? 2*x : 0 }', doubles)
  assert.equal(bomb.ok, false)
  assert.equal((await verifyCode(code, doubles)).ok, true)
})

test('even the maximum-size exported module can be checked again', async () => {
  const prefix = 'function solve(x){/*'
  const suffix = '*/return x*2}'
  const source = n => prefix + 'a'.repeat(n - prefix.length - suffix.length) + suffix
  const limit = 12 * 1024 - 'export \n'.length
  const first = await verifyCode(source(limit), doubles)
  assert.ok(first.ok, first.report)
  assert.equal(Buffer.byteLength(first.files[0].content), 12 * 1024)
  assert.ok((await verifyCode(first.files[0].content, doubles)).ok)
  assert.equal((await verifyCode(source(limit + 1), doubles)).ok, false)
})

test('offline CLI rechecks both exported files and returns nonzero after code tampering', async t => {
  const result = await verifyCode(fence('js', 'const solve = x => x * 2'), doubles)
  assert.ok(result.ok, result.report)
  const dir = await mkdtemp(join(tmpdir(), 'maoe-recheck-'))
  t.after(() => rm(dir, {recursive: true, force: true}))
  const paths = result.files.map(file => join(dir, file.name))
  for (const [i, path] of paths.entries()) await writeFile(path, result.files[i].content)
  const check = () => spawnSync(process.execPath,
    [fileURLToPath(new URL('../tools/recheck.mjs', import.meta.url)), ...paths],
    {encoding: 'utf8', env: {}, timeout: 8000})
  const success = check()
  assert.equal(success.status, 0, success.stderr || success.stdout)
  assert.match(success.stdout, /2\/2/)
  await writeFile(paths[0], 'export const solve = x => x')
  const failure = check()
  assert.equal(failure.status, 1)
  assert.match(failure.stdout, /未通过/)
})
