// Only the trusted verifier runs in Node. A fresh worker and a fresh QuickJS WASM
// instance receive each input separately. The reference answer stays in the parent.
import { isDeepStrictEqual, types } from 'node:util'
import { isMainThread, Worker, workerData, parentPort } from 'node:worker_threads'
import { parse } from 'acorn'

const KiB = 1024
const CASE_BYTES = 16 * KiB
const SOURCE_BYTES = 12 * KiB
const EXAMPLE_ERROR = '需要 2–8 个输入互异的 JSON 用例，每项仅含 input 和 expected。'
const CODE_ERROR = '请只提交一个同步 JavaScript 函数 function solve(input) { … }。'
const invalid = message => Object.assign(new Error(message), {code: 'PROTOCOL'})

function unfence(text, limit, languages, message) {
  if (typeof text !== 'string' || Buffer.byteLength(text) > limit) throw invalid(message)
  const trimmed = text.trim()
  const match = /^```(\w*)[ \t]*\r?\n([\s\S]*?)\r?\n```$/u.exec(trimmed)
  if (!match) return trimmed
  if (match[1] && !languages.includes(match[1].toLowerCase())) throw invalid(message)
  return match[2].trim()
}

function checkedCases(rows) {
  const fail = () => { throw invalid(EXAMPLE_ERROR) }
  // Also validate direct programmatic calls, including holes, accessors and cycles.
  let remaining = 2048
  function validate(value, depth) {
    if (--remaining < 0 || depth > 16) fail()
    if (value === null || typeof value === 'boolean') return
    if (typeof value === 'string' && value.length <= CASE_BYTES) return
    if (typeof value === 'number' && Number.isFinite(value) &&
        (!Number.isInteger(value) || Number.isSafeInteger(value))) return
    if (typeof value !== 'object' || types.isProxy(value)) fail()
    const array = Array.isArray(value)
    if (Object.getPrototypeOf(value) !== (array ? Array.prototype : Object.prototype)) fail()
    const keys = Reflect.ownKeys(value)
    if (array && keys.length !== value.length + 1) fail()
    for (const key of keys) {
      if (array && key === 'length') continue
      const desc = Object.getOwnPropertyDescriptor(value, key)
      if (typeof key !== 'string' || !desc.enumerable || !Object.hasOwn(desc, 'value')) fail()
      // Match the DSH JSON storage boundary before persisting a paid test-design receipt.
      if (['__proto__','prototype','constructor'].includes(key)) fail()
      if (array && (!/^(0|[1-9]\d*)$/.test(key) || +key >= value.length)) fail()
      validate(desc.value, depth + 1)
    }
  }
  validate(rows, 0)
  if (!Array.isArray(rows) || rows.length < 2 || rows.length > 8) fail()
  const json = JSON.stringify(rows)
  if (Buffer.byteLength(json) > CASE_BYTES) fail()
  rows = JSON.parse(json)
  for (const [i, row] of rows.entries()) {
    if (!row || !Object.hasOwn(row, 'input') || !Object.hasOwn(row, 'expected') ||
        Object.keys(row).length !== 2) fail()
    if (rows.slice(0, i).some(prev => isDeepStrictEqual(row.input, prev.input))) fail()
  }
  return rows
}

export function testCases(text) {
  try {
    return checkedCases(JSON.parse(unfence(text, CASE_BYTES, ['json'], EXAMPLE_ERROR)))
  } catch {
    throw invalid(EXAMPLE_ERROR)
  }
}

// Parse the module statically. No top-level expressions, imports, initializers
// other than function definitions, extra declarations, async or generators.
function solution(text) {
  const raw = unfence(text, SOURCE_BYTES, ['js', 'javascript', 'mjs'], CODE_ERROR)
  let body
  try {
    body = parse(raw, {ecmaVersion: 2023, sourceType: 'module'}).body.filter(n => n.type !== 'EmptyStatement')
  } catch { throw invalid(CODE_ERROR) }
  if (body.length !== 1) throw invalid(CODE_ERROR)
  const node = ['ExportNamedDeclaration', 'ExportDefaultDeclaration'].includes(body[0].type)
    ? body[0].declaration : body[0]
  const decl = node?.type === 'VariableDeclaration' && node.kind === 'const' &&
    node.declarations.length === 1 ? node.declarations[0] : null
  const fn = decl?.init ?? node
  if ((decl ?? node)?.id?.name !== 'solve' ||
      !['FunctionDeclaration','ArrowFunctionExpression','FunctionExpression'].includes(fn?.type) ||
      fn.params.length !== 1 || fn.params[0].type !== 'Identifier') throw invalid(CODE_ERROR)
  const queue = [fn]
  while (queue.length) {
    const n = queue.pop()
    if (n.async || n.generator || ['ImportExpression','MetaProperty','AwaitExpression'].includes(n.type)) {
      throw invalid(CODE_ERROR)
    }
    for (const value of Object.values(n)) {
      if (value && typeof value === 'object') queue.push(value)
    }
  }
  const source = raw.slice(node.start, node.end)
  if (Buffer.byteLength('export ' + source + '\n') > SOURCE_BYTES) throw invalid(CODE_ERROR)
  return source
}

// Evaluated only in QuickJS, before the candidate. Capture primitives before it
// can patch prototypes. Rebuild a strictly JSON-shaped result without calling
// getters, toJSON, or user-defined string coercion. Never dump guest exceptions.
const CHECKER = `(() => {
  delete globalThis.eval
  delete Function.prototype.constructor
  delete globalThis.Function
  delete Math.random
  const { parse, stringify } = JSON
  const { create, freeze, keys, hasOwn, getPrototypeOf, setPrototypeOf, getOwnPropertyDescriptor } = Object
  const plain = Object.prototype, list = Array.prototype, isArray = Array.isArray
  const ownKeys = Reflect.ownKeys, finite = Number.isFinite
  function immutable(x) {
    if (x && typeof x === 'object') {
      for (const key of keys(x)) immutable(x[key])
      freeze(x)
    }
    return x
  }
  let budget = 8192, nodes = 2048
  function clean(x, depth) {
    if (--nodes < 0 || depth > 16) throw 0
    if (typeof x === 'string' && (budget -= x.length) >= 0) return x
    if (x === null || typeof x === 'boolean' || finite(x)) return x
    if (typeof x !== 'object') throw 0
    const array = isArray(x), proto = getPrototypeOf(x), names = ownKeys(x)
    if (array ? proto !== list || names.length !== x.length + 1 : proto !== plain && proto !== null) throw 0
    const copy = array ? setPrototypeOf([], null) : create(null)
    for (let i = 0; i < (array ? x.length : names.length); i++) {
      const key = array ? '' + i : names[i]
      const d = getOwnPropertyDescriptor(x, key)
      if (typeof key !== 'string' || (budget -= key.length) < 0 ||
          !d || !d.enumerable || !hasOwn(d, 'value')) throw 0
      copy[key] = clean(d.value, depth + 1)
    }
    return copy
  }
  return (solve, json) => {
    const value = solve(immutable(parse(json)))
    try {
      const output = stringify(clean(value, 0))
      return output.length <= 8192 ? output : ''
    } catch { return '' }
  }
})()`

async function guest(source, input) {
  const { newQuickJSWASMModuleFromVariant } = await import('quickjs-emscripten-core')
  const { default: release } = await import('@jitl/quickjs-wasmfile-release-sync')
  const wasm = await newQuickJSWASMModuleFromVariant(release)
  // The worker wall-clock limit covers initialization. Start the candidate's
  // separate 150 ms allowance before compiling any untrusted source.
  let deadline = Infinity
  let expired = false
  const rt = wasm.newRuntime({
    memoryLimitBytes: 8 * 1024 * KiB, maxStackSizeBytes: 256 * KiB,
    interruptHandler: () => (expired ||= performance.now() > deadline),
  })
  const vm = rt.newContext({intrinsics: {
    BaseObjects: true, Eval: true, RegExp: true, StringNormalize: true, JSON: true, MapSet: true,
  }})
  const handles = []
  function take(handle) {
    handles.push(handle)
    return handle
  }
  const opts = { type: 'global', strict: true }
  try {
    const runner = take(vm.evalCode(CHECKER, 'check.js', opts))
    if (runner.error) return {error: '隔离校验器初始化失败'}
    deadline = performance.now() + 150
    const fn = take(vm.evalCode(source + '\nsolve', 'solve.js', opts))
    if (fn.error) return {error: 'QuickJS 无法加载函数，请检查语法'}
    const arg = take(vm.newString(JSON.stringify(input)))
    const answer = take(vm.callFunction(runner.value, vm.undefined, fn.value, arg))
    if (expired || performance.now() > deadline) return {error: '执行超时'}
    if (answer.error) return {error: '执行异常，请检查输入类型、只读入参和资源上限'}
    const json = vm.getString(answer.value)
    if (!json || Buffer.byteLength(json) > 8192) return {error: '返回值须为 8 KiB 以内的普通 JSON 数据'}
    return {value: JSON.parse(json)}
  } finally {
    for (const handle of handles.reverse()) handle.dispose()
    vm.dispose()
    rt.dispose()
  }
}

const unavailable = {error: 'QuickJS 未能完成校验，请检查安装和资源限制'}
if (!isMainThread && workerData?.task === 'maoe-quickjs') {
  parentPort.postMessage(await guest(workerData.source, workerData.input).catch(() => unavailable))
} else {
  // Code previews await this import before issuing a payment ticket. Exercise
  // the real worker, WASM binary and JS bindings, even on a partial install.
  const probe = await execute('function solve(input) { return input + 1 }', 1).catch(() => unavailable)
  if (probe.value !== 2) throw Object.assign(new Error(unavailable.error), {code: 'DEPENDENCY'})
}

// Wall-clock backstop for time spent in native WASM, including regexp operations.
function execute(source, input) {
  return new Promise(resolve => {
    const worker = new Worker(new URL(import.meta.url), {
      workerData: {task: 'maoe-quickjs', source, input}, env: {}, execArgv: [],
      resourceLimits: {maxOldGenerationSizeMb: 48, stackSizeMb: 2},
      stdout: true, stderr: true,
    })
    const timer = setTimeout(() => finish({error: '执行超时'}), 1800)
    let finished = false
    function finish(result) {
      if (finished) return
      finished = true
      clearTimeout(timer)
      worker.terminate().then(() => resolve(result), () => resolve(unavailable))
    }
    worker.once('message', finish)
    worker.once('error', () => finish(unavailable))
    worker.once('exit', () => finish(unavailable))
  })
}

function show(value) {
  const str = JSON.stringify(value)
  return str.length > 110 ? str.slice(0, 110) + '…' : str
}

export async function verifyCode(text, cases) {
  const failure = report => ({ok: false, report, files: []})
  try {
    const examples = checkedCases(cases)
    const source = solution(text)
    for (const [i, {input, expected}] of examples.entries()) {
      const result = await execute(source, input)
      if (result.error || !isDeepStrictEqual(result.value, expected)) {
        const reason = result.error || '实际 ' + show(result.value)
        return failure(`QuickJS 第 ${i + 1}/${examples.length} 例未通过。输入 ${show(input)}，预期 ${show(expected)}，${reason}。`)
      }
    }
    return {
      ok: true, report: `QuickJS WASM 通过 ${examples.length}/${examples.length} 个独立用例。`,
      files: [
        {name: 'solve.mjs', content: 'export ' + source + '\n'},
        {name: 'cases.json', content: JSON.stringify(examples)},
      ],
    }
  } catch (error) {
    return failure(error?.code === 'PROTOCOL' ? error.message : unavailable.error)
  }
}
