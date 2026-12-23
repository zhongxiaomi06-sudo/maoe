// Staged projects only. Copy just the approved files, never run in the
// project itself. No shell, package scripts, dependency install or environment
// inheritance. The OS policy is the boundary; Node permissions are additional.
import {spawn} from 'node:child_process'
import assert from 'node:assert'
import {randomUUID} from 'node:crypto'
import {copyFile, lstat, mkdir, mkdtemp, realpath, rm, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {dirname, extname, join} from 'node:path'
import {allowed, readSource} from './project-files.mjs'
import {checkCSS} from './project-css.mjs'
import {SANDBOX,NODE,TYPESCRIPT,PROFILE} from './project-semantic.mjs'
import {sanitizeText} from './research-sources.mjs'

const PYTHON_ROOT = '/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework'
const PYTHON = PYTHON_ROOT + '/Versions/3.9/Resources/Python.app/Contents/MacOS/Python'
const PYTHON_PROFILE = PROFILE + `
(allow file-read* file-map-executable (subpath "${PYTHON_ROOT}"))
(allow file-read-metadata file-test-existence (path-ancestors (param "PROGRAM")))`

// TypeScript stripping needs Node's built-in WASM parser. Compile the result
// as a module without linking, importing or evaluating any user code.
const TS_PARSE = `import {stripTypeScriptTypes} from 'node:module'
import {readFileSync} from 'node:fs'
import {SourceTextModule} from 'node:vm'
const js=stripTypeScriptTypes(readFileSync(process.argv[1],'utf8'),{mode:'strip'})
new SourceTextModule(js)
process.stdout.write(js)`

// Only the parser above needs WASM. The test process keeps --jitless and
// receives stripped modules by pipe, never via command-line arguments.
const TS_LOADER = 'data:text/javascript;base64,'+Buffer.from(`
  import {registerHooks} from 'node:module'
  import {pathToFileURL} from 'node:url'
  const chunks=[]
  for await (const chunk of process.stdin) chunks.push(chunk)
  const sources=new Map(JSON.parse(Buffer.concat(chunks).toString('utf8'))
    .map(([name,body])=>[pathToFileURL(name).href,body]))
  const read=sources.get.bind(sources)
  registerHooks({load(url,ctx,next){
    const source=read(url)
    return source===undefined ? next(url,ctx) : {source,format:'module',shortCircuit:true}
  }})
`).toString('base64')
// This process sees only the pinned parser and inert text. No project
// tsconfig, plugins, compiler host, resolution, emit or evaluation.
const JSX_PARSE = `const ts=require('./parser.cjs')
if(ts.version!=='5.9.3')process.exit(2)
const inputs=JSON.parse(require('node:fs').readFileSync(process.argv[1],'utf8'))
for(const [i,[kind,text]] of inputs.entries()){
  const file=ts.createSourceFile('input.'+kind.toLowerCase(),text,ts.ScriptTarget.Latest,false,ts.ScriptKind[kind])
  const first=file.parseDiagnostics[0]
  if(!first)continue
  const at=file.getLineAndCharacterOfPosition(first.start??0)
  process.stdout.write([i,at.line+1,at.character+1,first.code].join(' '))
  process.exitCode=1
  break
}`
const PY_PARSE = "import sys; compile(open(sys.argv[1], encoding='utf-8-sig').read(), sys.argv[1], 'exec', dont_inherit=True)"
const types = new Map([
  ['.json', 'JSON'], ['.js', 'JavaScript'], ['.mjs', 'JavaScript'], ['.cjs', 'JavaScript'],
  ['.ts', 'TypeScript'], ['.mts', 'TypeScript'], ['.py', 'Python'],
  ['.html', 'asset'], ['.css', 'CSS'], ['.tsx', 'TSX'], ['.md', 'asset'],
  ['.jsx', 'JSX'], ['.scss', 'stylesheet'], ['.less', 'stylesheet'],
])
const MAX_OUTPUT = 48 * 1024
const problem = output => ({ok: false, output})
// Only a host-side abort, timer or failed process launch can set this marker.
// Test diagnostics are untrusted and must not impersonate a host failure.
const unavailable = (output='检查已取消或超时') => ({ok:false, hostInterrupted:true, output})
export const moduleTarget = path => !/\.d\.m?ts$/.test(path) && /\.(?:[mc]?js|m?ts|json)$/.test(path)

function diagnostic(text, work) {
  const safe = sanitizeText(text.replaceAll(work + '/', '').replaceAll(NODE, 'node'))
  return safe.split('\n').filter(line =>
    /^(not ok\b|\s*(?:error|location|code|expected|actual|operator):|[\w.]*(?:Error|Exception)(?: \[\w+\])?:|[^\s]+:\d+$)/i.test(line))
    .slice(0, 9).join('\n').slice(0, 800)
}

// The maintenance path uses actual node:test events. A log line mentioning
// ERR_ASSERTION or an Error with that code is not an AssertionError. This
// fixed reporter runs inside the same sandbox without any extra file access.
async function* checkReporter(events, prefix, collectNames, control) {
  const {AssertionError} = await import('node:assert')
  const {inspect} = await import('node:util')
  const show = value => inspect(value, {customInspect: false, depth: 2, maxArrayLength: 6,
    maxStringLength: 160, breakLength: Infinity}).slice(0, 240)
  let tests = 0, failed = 0, assertions = 0, valid = true, plan, summary
  const messages = [], names = []
  for await (const {type, data} of events) {
    if (type === 'test:plan' && data.nesting === 0) plan = data.count
    if (type === 'test:summary') summary = data
    if (type !== 'test:fail' && type !== 'test:pass') continue
    const leaf = data.details.type === 'test'
    if (leaf) tests++
    if (leaf && collectNames && (type === 'test:pass' || control)) {
      if (names.length < 64 && data.name.length <= 512) names.push(data.name)
      else valid = false
    }
    if (data.skip || data.todo) valid = false
    if (type !== 'test:fail') continue
    if (leaf) failed++
    const error = data.details.error, cause = error?.cause
    if (error?.failureType === 'subtestsFailed') continue
    const assertion = leaf && error?.failureType === 'testCodeFailure' &&
      cause instanceof AssertionError && cause.code === 'ERR_ASSERTION'
    if (assertion) assertions++
    else valid = false
    if (control && cause?.operator !== control) valid = false
    if (messages.length < 3) {
      const name = String(data.name).slice(0, 160)
      const details = assertion ? '\nexpected: '+show(cause.expected)+'\nactual: '+show(cause.actual)+
        '\noperator: '+show(cause.operator) : ''
      messages.push('not ok '+data.testNumber+' - '+name+' ('+data.line+':'+data.column+')\n'+
        String(error?.message || 'unknown error').slice(0, 280)+details)
    }
  }
  const counts = summary?.counts
  const complete = valid && tests > 0 && plan > 0 && counts?.topLevel === plan &&
    counts.tests === tests && counts.failed === failed && counts.passed + failed === tests &&
    !counts.cancelled && !counts.skipped && !counts.todo && summary.success === (failed === 0)
  yield '\n'+prefix+JSON.stringify({complete, tests, failed, assertions, messages, names})+'\n'
}

// Frame the summary separately from ordinary test output. This prevents a
// printed sample transcript being parsed as a result, not a security boundary.
function reporter(prefix, collectNames, control) {
  const source = 'export default events=>('+checkReporter.toString()+')(events,'+
    JSON.stringify(prefix)+','+(collectNames===true)+','+JSON.stringify(control)+')'
  return 'data:text/javascript;base64,'+Buffer.from(source).toString('base64')
}

function observeModules(targets) {
  // Observe the *successful* run. An early injected assertion failure in
  // the control could prevent a legitimate later dynamic import. Keep
  // per-module markers out of execArgv and remove them before loading tests.
  const source = `import {registerHooks} from 'node:module'
    import {pathToFileURL} from 'node:url'
    import {writeSync} from 'node:fs'
    const ids=JSON.parse(process.env.MAOE_OBSERVATIONS)
    delete process.env.MAOE_OBSERVATIONS
    const seen=new Map(${JSON.stringify(targets)}.map((file,i)=>[pathToFileURL(file).href,ids[i]]))
    const marker=seen.get.bind(seen),write=writeSync
    registerHooks({load(url,ctx,next){
      const value=next(url,ctx)
      const id=marker(url)
      if(id)write(1,'\\n'+id+' loaded\\n')
      return value
    }})`
  return 'data:text/javascript;base64,'+Buffer.from(source).toString('base64')
}

// After a green engineering run, rerun the same bytes in a fresh sandbox.
// Only the test's own assert imports are faulted. A genuinely exercised
// assertion must now fail each leaf with the probe's operator. This does
// not measure the semantic strength of the comparison.
function negativeControl(token) {
  const exports = Object.keys(assert).filter(k => !['AssertionError','Assert'].includes(k))
  const stub = `import {AssertionError, Assert} from 'node:assert'
    const fail=()=>{throw new AssertionError({operator:${JSON.stringify(token)},message:'control'})}
    for(const key of ${JSON.stringify(exports)})fail[key]=fail
    Object.assign(fail,{AssertionError,Assert})
    export default fail
    export {AssertionError,Assert,${exports.map(k=>'fail as '+k).join(',')}}`
  const source = `import {registerHooks} from 'node:module'
    import {pathToFileURL} from 'node:url'
    const entry=pathToFileURL(process.argv[1]).href
    registerHooks({
      resolve(id,ctx,next){
        if(ctx.parentURL===entry && ['node:assert','node:assert/strict','assert','assert/strict'].includes(id))
          return {url:'data:text/javascript;base64,${Buffer.from(stub).toString('base64')}',shortCircuit:true}
        return next(id,ctx)
      }
    })`
  return 'data:text/javascript;base64,'+Buffer.from(source).toString('base64')
}

function classified(out, err, work, code, prefix, collectNames, probe) {
  const reports = out.split('\n').filter(line => line.startsWith(prefix))
  let report
  if (reports.length === 1) {
    try { report = JSON.parse(reports[0].slice(prefix.length)) } catch { /* incomplete */ }
  }
  if (probe?.control) {
    const sameCases = Array.isArray(report?.names) &&
      JSON.stringify(report.names.sort()) === JSON.stringify([...probe.names].sort())
    return {ok: sameCases && code === 1 && !err.trim() && report.complete === true &&
      report.tests === probe.names.length && report.failed === report.tests && report.assertions === report.tests}
  }
  const details = Array.isArray(report?.messages) && report.messages.every(m => typeof m === 'string') ?
    report.messages.join('\n') : ''
  const hint = sanitizeText(details.replaceAll(work+'/', '').replaceAll(NODE, 'node')).slice(0, 1800) ||
    diagnostic(err, work)
  if (report?.complete === true && Number.isSafeInteger(report.tests) && report.tests > 0 && !err.trim() &&
      Number.isSafeInteger(report.failed) && report.failed <= report.tests &&
      Number.isSafeInteger(report.assertions) && report.assertions <= report.failed) {
    if (code === 0 && report.failed === 0) {
      if (!collectNames) return {ok:true, count:report.tests}
      if (!Array.isArray(report.names) || report.names.length !== report.tests ||
          report.names.length > 64 || !report.names.every(name => typeof name === 'string' &&
          name.length <= 512 && !/[\r\n]/.test(name) && sanitizeText(name) === name)) {
        return problem('测试名称未通过检查')
      }
      const lines = new Set(out.split('\n'))
      const loaded = probe?.targets.filter((_,i)=>lines.has(probe.ids[i]+' loaded'))
      if (probe && !loaded.length)
        return {ok:false, classification:'evidence', output:'测试没有加载本单的实现模块'}
      return {ok:true, count:report.tests, names:report.names, loaded}
    }
    if (code === 1 && report.failed > 0 && report.assertions > 0 && details) {
      return {ok: false, classification: 'assertion', output: hint}
    }
  }
  return problem('未取得完整有效的 node:test 结果。'+hint)
}

// Kill even a test with a blocked event loop or a handler for SIGTERM.
// No fork is permitted in the sandbox. Wait for process exit before cleanup.
function isolated(work, kind, path, signal, classify = false, collectNames = false, probe, stripped) {
  const py = kind === 'Python', ts = kind === 'TypeScript', test = kind === 'test'
  const program = py ? PYTHON : NODE
  const file = './' + path
  const prefix = test && classify ? 'MAOE_TEST_RESULT_'+randomUUID()+' ' : null
  const jsx = kind === 'components'
  const preload = probe && (probe.control ? negativeControl(probe.token) : observeModules(probe.targets))
  const args = py ? ['-I', '-B', '-S', '-c', PY_PARSE, file] : [
    '--permission', '--allow-fs-read=' + work, '--no-addons', '--no-global-search-paths',
    '--disable-sigusr1', '--disable-proto=throw', '--disallow-code-generation-from-strings',
    '--max-old-space-size=96', '--disable-wasm-trap-handler', '--no-warnings',
    ...ts ? ['--input-type=module', '--experimental-vm-modules', '--eval', TS_PARSE]
      : jsx ? ['--jitless', '--input-type=commonjs', '--eval', JSX_PARSE]
      : ['--jitless', ...(stripped ? ['--import='+TS_LOADER] : []), ...(preload ? ['--import='+preload] : []),
          test ? '--test-reporter='+(prefix ? reporter(prefix,collectNames,probe?.control && probe.token) : 'tap') : '--check'],
    '--', file,
  ]
  if (signal.aborted) return Promise.resolve(unavailable())
  return new Promise(resolve => {
    const child = spawn(SANDBOX, [
      '-D', 'PROGRAM=' + program, '-D', 'WORK=' + work, '-p', py ? PYTHON_PROFILE : PROFILE,
      program, ...args,
    ], {cwd: work, env: {HOME: work, TMPDIR: work, LANG: 'C', NO_COLOR: '1',
      ...(probe?.ids ? {MAOE_OBSERVATIONS:JSON.stringify(probe.ids)} : {})},
      stdio: [stripped?'pipe':'ignore', 'pipe', 'pipe'], shell: false})
    let bytes = 0, reason = ''
    const stdout = [], stderr = []
    const stop = message => {
      if (reason) return
      reason = message
      child.kill('SIGKILL')
    }
    const cancel = () => stop('检查已取消或超时')
    const timer = setTimeout(cancel, 4000)
    signal.addEventListener('abort', cancel, {once: true})
    if (stripped) {
      child.stdin.on('error',()=>stop('无法启动受限检查'))
      child.stdin.end(stripped)
    }
    for (const [stream, chunks] of [[child.stdout, stdout], [child.stderr, stderr]]) {
      stream.on('data', chunk => {
        if ((bytes += chunk.length) > (ts?160*1024:MAX_OUTPUT))
          stop(ts?'类型擦除结果过大':'输出超过 48 KiB，已停止')
        else chunks.push(chunk)
      })
    }
    child.on('error', () => stop('无法启动受限检查'))
    child.once('close', (code, endedBy) => {
      clearTimeout(timer)
      signal.removeEventListener('abort', cancel)
      if (reason) return resolve(reason==='检查已取消或超时'||reason==='无法启动受限检查'
        ? unavailable(reason) : problem(reason))
      const out = Buffer.concat(stdout).toString('utf8')
      const err = Buffer.concat(stderr).toString('utf8')
      if (jsx) {
        if (code===0&&!out&&!err) return resolve({ok:true})
        const match=/^(\d+) (\d+) (\d+) (\d+)$/.exec(out)
        if (code===1&&match) return resolve({ok:false,index:Number(match[1]),
          output:match[2]+':'+match[3]+' TS'+match[4]})
        return resolve(unavailable('缺少受限运行环境 TypeScript 5.9.3'))
      }
      if (prefix && !endedBy) return resolve(classified(out, err, work, code, prefix, collectNames, probe))
      if (code !== 0 || endedBy) {
        const hint = diagnostic(err + '\n' + out, work)
        return resolve(problem('隔离检查失败' + (hint ? '\n' + hint : '，请检查运行环境或依赖')))
      }
      if (!test) return resolve(ts?{ok:true,source:out}:{ok:true})
      // Invoke each test module directly. Node's --test discovery would count
      // an empty .test.mjs as one passing test that only loads the file.
      const tally = key => {
        const rows = [...out.matchAll(new RegExp('^# ' + key + ' ([0-9]+)$', 'gm'))]
        return rows.length === 1 ? Number(rows[0][1]) : null
      }
      const n = tally('tests')
      const plan = /^1\.\.([1-9][0-9]*)$/m.exec(out)
      if (!/^TAP version 13$/m.test(out) || !plan || !/^# duration_ms [0-9.]+$/m.test(out) ||
          !n || tally('pass') !== n || /^not ok /m.test(out) ||
          !['fail', 'cancelled', 'skipped', 'todo'].every(k => tally(k) === 0)) {
        return resolve(problem('未取得完整通过的 node:test 用例，空文件、跳过与待办均不通过'))
      }
      resolve({ok: true, count: n})
    })
  })
}

export async function runChecks(dir, paths, signal, {classify = false, collectNames = false, targets} = {}) {
  if (collectNames && !classify) return problem('收集测试名称需要结构化检查')
  if (targets !== undefined && (!collectNames || !Array.isArray(targets) || !targets.length ||
      !targets.every(f => Array.isArray(paths) && paths.includes(f) && !f.endsWith('.test.mjs')))) {
    return problem('需要本单的实现文件清单')
  }
  if (process.platform !== 'darwin' || process.arch !== 'arm64') {
    return problem('当前平台无法提供受限检查，只支持安装了 sandbox-exec 的 Apple 芯片 Mac')
  }
  if (!Array.isArray(paths) || !paths.length || paths.length > 64 ||
      !paths.every(p => allowed(p) && types.has(extname(p))) ||
      new Set(paths.map(p => p.normalize().toLowerCase())).size !== paths.length) {
    return problem('需要 1 至 64 个已批准、互不重复且可识别的相对文件路径')
  }
  const deadline = AbortSignal.timeout(16000)
  const stop = signal ? AbortSignal.any([signal, deadline]) : deadline
  let work, parser
  try {
    if (stop.aborted) return problem('检查已取消')
    const programs = [SANDBOX, NODE]
    if (paths.some(p => p.endsWith('.py'))) programs.push(PYTHON)
    for (const program of programs) {
      const st = await lstat(program).catch(() => null)
      if (!st?.isFile() || !(st.mode & 0o111)) {
        return problem('缺少受限运行环境 ' + (program === PYTHON ? 'Python 3.9 Command Line Tools' :
          program === NODE ? 'MAOE Node 26' : 'sandbox-exec') + '，未运行')
      }
    }
    work = await realpath(await mkdtemp(join(tmpdir(), 'maoe-check-')))
    const assets = [], syntax = [], tests = [], components=[]
    for (const path of paths) {
      if (stop.aborted) return unavailable()
      const text = await readSource(dir, path)
      const kind = types.get(extname(path))
      if (kind === 'JSON') {
        try { JSON.parse(text) } catch { return problem(path + ' 的 JSON 无法解析') }
      }
      if (kind === 'CSS') {
        const error = checkCSS(text)
        if (error) return problem(path + ' ' + error)
      }
      if (kind === 'stylesheet') {
        assets.push(path)
        continue
      }
      if (kind === 'asset') assets.push(path)
      else syntax.push(path)
      if (kind === 'TSX' || kind === 'JSX') {
        components.push({path,kind,text})
        continue
      }
      if (path.endsWith('.test.mjs')) {
        if (!text.includes('node:test')) return problem(path + ' 未使用 node:test')
        tests.push(path)
      }
      const target = join(work, path)
      await mkdir(dirname(target), {recursive: true, mode: 0o700})
      await writeFile(target, text, {flag: 'wx', mode: 0o400})
    }
    if (classify && !tests.length) return problem('维护检查要求至少一个获批的 .test.mjs 测试文件')
    if (components.length) {
      // One parser process for the batch. Neither TSX/JSX nor the compiler
      // is ever copied into the executable tests' workspace.
      if (await realpath(TYPESCRIPT).catch(() => '') !== TYPESCRIPT ||
          !(await lstat(TYPESCRIPT)).isFile()) return unavailable('缺少受限运行环境 TypeScript，未检查 JSX/TSX')
      parser = await realpath(await mkdtemp(join(tmpdir(), 'maoe-tsx-')))
      await copyFile(TYPESCRIPT,join(parser,'parser.cjs'))
      const data=JSON.stringify(components.map(({kind,text})=>[kind,text]))
      await writeFile(join(parser,'inputs.json'),data,{flag:'wx',mode:0o400})
      const result=await isolated(parser,'components','inputs.json',stop)
      if (!result.ok) {
        const item=components[result.index]
        if (!item) return result
        return problem(item.path+' '+item.kind+' 语法检查未通过。\n'+item.kind+'Error: '+result.output)
      }
    }
    const typed=[]
    for (const path of syntax) {
      const kind = types.get(extname(path))
      if (['JSON','CSS','TSX','JSX'].includes(kind)) continue
      const result = await isolated(work, kind, path, stop)
      if (result.hostInterrupted) return result
      if (!result.ok) return problem(path + ' ' + kind + ' 语法检查未通过。' + result.output)
      if (kind==='TypeScript' && tests.length) typed.push([path,result.source])
    }
    const stripped=typed.length?JSON.stringify(typed):undefined
    let total = 0
    const failures = [], names = [], controls = []
    const modules = targets?.filter(moduleTarget)
    const loaded = new Set()
    if (targets && !modules.length && !(paths.some(p=>p.endsWith('.html')) &&
        targets.some(p=>/\.(?:css|html)$/.test(p)))) {
      return {ok:false,classification:'evidence',output:'仅有静态检查目标，无法验证实现模块或页面交互'}
    }
    for (const path of tests) {
      const observe = modules?.length ? {targets:modules, ids:modules.map(()=>randomUUID())} : undefined
      const result = await isolated(work, 'test', path, stop, classify, collectNames, observe, stripped)
      if (result.hostInterrupted || result.classification === 'evidence') return result
      if (result.classification === 'assertion') {
        failures.push(path+' '+result.output)
        continue
      }
      if (!result.ok) return problem(path + ' ' + result.output)
      for (const module of result.loaded ?? []) loaded.add(module)
      if (targets) controls.push({path, names: result.names})
      if (collectNames) names.push(...result.names)
      total += result.count
    }
    if (stop.aborted) return unavailable()
    if (failures.length) return {ok:false, classification:'assertion', output:failures.join('\n').slice(0, 2000)}
    const missing = modules?.filter(path=>!loaded.has(path))
    if (missing?.length) return {ok:false,classification:'evidence',loadedTargets:[...loaded],
      output:('测试未加载 '+missing.length+' 个实现模块。'+missing.join('、')).slice(0,1500)}
    for (const {path,names} of controls) {
      const probe = {names,token:randomUUID(),control:true}
      const check = await isolated(work,'test',path,stop,true,true,probe,stripped)
      if (stop.aborted || check.hostInterrupted) return unavailable()
      if (!check.ok) return {ok:false,classification:'evidence',output:'未验证每项测试的断言'}
    }
    const staticReport = [
      paths.some(p => p.endsWith('.css')) ? 'CSS 仅检查结构，未验证属性兼容性或视觉效果。' : '',
      paths.some(p => p.endsWith('.tsx')) ? 'TSX 仅检查语法，未检查类型、解析依赖、执行框架构建或验证视觉效果。' : '',
      paths.some(p => p.endsWith('.jsx')) ? 'JSX 仅检查语法，未执行模块、框架构建或视觉验证。' : '',
      paths.some(p => /\.(?:scss|less)$/.test(p)) ? 'SCSS、LESS 仅作静态材料，未执行样式预处理或视觉验证。' : '',
    ].filter(Boolean).join('\n')
    const output = [
      syntax.length ? '语法与解析检查通过 ' + syntax.length + ' 个文件。' : '',
      modules?.length ? '测试实际加载 '+loaded.size+' 个目标模块。' : '',
      staticReport,
      syntax.some(p => types.get(extname(p)) === 'TypeScript') ? 'TypeScript 仅检查可擦除语法，不检查类型。' : '',
      assets.length ? '仅作为材料读取，未验收内容或外观的文件有 ' + assets.join('、') + '。' : '',
      total ? 'node:test 共 ' + total + ' 项通过，运行了 ' + tests.length + ' 个测试文件。'
        : '本阶段没有运行 node:test，不能据此确认功能通过。',
    ].filter(Boolean).join('\n')
    return {ok: Boolean(syntax.length), output: output.slice(0, 1500),
      ...(targets ? {loadedTargets:modules} : {}),
      ...(staticReport ? {staticReport} : {}), ...(collectNames ? {names} : {})}
  } catch {
    return problem('检查未完成，请核对副本路径、文件权限和隔离运行环境')
  } finally {
    await Promise.all([work,parser].filter(Boolean).map(dir=>rm(dir,{recursive:true,force:true})))
  }
}
