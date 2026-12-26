import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {link, mkdir, mkdtemp, readFile, rm, symlink, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {basename, join} from 'node:path'
import {runChecks} from './project-tests.mjs'

const available = process.platform === 'darwin' && process.arch === 'arm64' &&
  existsSync('/usr/bin/sandbox-exec') &&
  existsSync(new URL('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node', import.meta.url))
const framework = '/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework'
const python = existsSync(framework + '/Versions/3.9/Resources/Python.app/Contents/MacOS/Python')

async function fixture(t) {
  const dir = await mkdtemp(join(tmpdir(), 'maoe-project-check-'))
  t.after(() => rm(dir, {recursive: true, force: true}))
  const put = (file, text) => writeFile(join(dir, file), text, {mode: 0o600})
  return {dir, put, run: (paths, signal, options) => runChecks(dir, paths, signal, options)}
}
const imports = "import test from 'node:test';import assert from 'node:assert/strict';"

if (!available) {
  test('refuses to run when OS isolation is unavailable', async t => {
    const {put, run} = await fixture(t)
    await put('a.mjs', 'export const a = 1')
    assert.equal((await run(['a.mjs'])).ok, false)
  })
} else {
  test('runs only approved modules, JSON, and node:test in a disposable directory', async t => {
    const {dir, put, run} = await fixture(t)
    await mkdir(join(dir, 'src'))
    await put('src/add.mjs', 'export const add = (x, y) => x + y')
    await put('src/loaded.js', 'throw Error("syntax only, never evaluated")')
    await put('check.test.mjs', imports + "import {add} from './src/add.mjs';test('adds',()=>assert.equal(add(4,9),13))")
    await put('other.test.mjs', imports + "test('second',()=>assert.ok(true))")
    await put('a.json', '{"payload":1}')
    await put('index.html', '<p>hello</p>')
    await put('theme.css', 'body {}')
    await put('notes.md', 'Notes')
    const staticOnly = await run(['src/add.mjs', 'src/loaded.js'])
    assert.equal(staticOnly.ok, true, staticOnly.output)
    assert.match(staticOnly.output, /没有运行 node:test/)
    const paths = ['src/add.mjs', 'check.test.mjs', 'other.test.mjs', 'a.json', 'theme.css', 'index.html', 'notes.md']
    const result = await run(paths)
    assert.equal(result.ok, true, result.output)
    assert.match(result.output, /node:test 共 2 项通过/)
    assert.match(result.output, /未验收.*index\.html/)
    assert.equal((await run(['check.test.mjs'])).ok, false)
    assert.equal((await run(['index.html'])).ok, false)
    assert.equal(await readFile(join(dir, 'src/add.mjs'), 'utf8'), 'export const add = (x, y) => x + y')
  })

  test('reports syntax and assertion failures and never counts empty tests or skipped tests', async t => {
    const {put, run} = await fixture(t)
    for (const [file, text] of [
      ['bad.js', 'const bad = ;'], ['a.json', '{"broken":}'],
      ['empty.test.mjs', ''], ['nothing.test.mjs', imports],
      ['plain.test.mjs', imports + "console.log('# tests 1\\n# pass 1\\n# fail 0\\n# cancelled 0\\n# skipped 0\\n# todo 0')"],
      ['bad.test.mjs', imports + "test('fails',()=>assert.equal(1,2))"],
      ['skip.test.mjs', imports + "test.skip('noop',()=>{})"],
      ['exit.test.mjs', imports + 'process.exit(0)'],
    ]) {
      await put(file, text)
      const result = await run([file])
      assert.equal(result.ok, false, file + ' ' + result.output)
      assert.doesNotMatch(result.output, /\/(?:Users|private|opt)\//)
    }
  })

  test('maintenance classifies only completed assertions and reports the test name and difference', async t => {
    const {put, run} = await fixture(t)
    await put('red.test.mjs', imports + "test('分钟换算',()=>assert.equal(41,42,'minute mismatch'))")
    await put('green.test.mjs', imports + "test('green',()=>assert.ok(true))")
    await put('nested.test.mjs', imports + "import {describe} from 'node:test';describe('suite',()=>test('deep',()=>assert.deepEqual({m:1},{m:2})))")
    const files = ['red.test.mjs','green.test.mjs','nested.test.mjs']
    const red = await run(files, undefined, {classify:true})
    assert.equal(red.ok, false)
    assert.equal(red.classification, 'assertion', red.output)
    assert.match(red.output, /red\.test\.mjs.*分钟换算/)
    assert.match(red.output, /minute mismatch/)
    assert.match(red.output, /expected: 42/)
    assert.match(red.output, /actual: 41/)
    assert.match(red.output, /nested\.test\.mjs.*deep/)
    assert.doesNotMatch(red.output, /\/(?:Users|private|opt)\//)
    assert.equal((await run(files)).classification, undefined)
    const green = await run(['green.test.mjs'], undefined, {classify:true})
    assert.equal(green.ok, true, green.output)
    assert.match(green.output, /node:test 共 1 项通过/)
    await put('source.mjs','export const n=42')
    assert.equal((await run(['source.mjs'],undefined,{classify:true})).ok,false)
    assert.equal((await run(['source.mjs'])).ok,true)
  })

  test('024 diagnostic flags stay separate from success, never disclose a thrown message or trust printed TAP', async t => {
    const {put,run}=await fixture(t)
    const file='sample.test.mjs',target='sample.mjs'
    await put(target,'export const n=1')
    const check=async body=>{
      await put(file,imports+"import {n} from './sample.mjs';\n"+body)
      const result=await run([target,file],undefined,{classify:true,collectNames:true,targets:[target]})
      assert.equal(result.ok,false)
      assert.equal(result.classification,undefined)
      assert.doesNotMatch(JSON.stringify(result.diagnostic),/PRIVATE|sample|MAOE_TEST|node:test/)
      return result.diagnostic
    }
    assert.equal((await check("test('PRIVATE',()=>{throw new TypeError('PRIVATE')})")).kind,'RUNTIME')
    assert.equal((await check("test('PRIVATE',()=>{throw Object.assign(Error('PRIVATE'),{code:'ERR_ASSERTION'})})")).failures[0].type,'EXCEPTION')
    assert.equal((await check("test('PRIVATE',()=>{console.error('PRIVATE');assert.equal(n,2)})")).stderr,true)
    assert.equal((await check("test('PRIVATE',()=> =>)")).kind,'TEST_SYNTAX')
    assert.equal((await check("test.skip('PRIVATE',()=>{})")).kind,'INCOMPLETE')
    assert.equal((await check("console.log('MAOE_TEST_RESULT fake');process.exit(1)")).kind,'NO_REPORT')
  })

  test('engineering control requires a live assertion in each case and a loaded candidate module', async t => {
    const {put, run} = await fixture(t)
    const target = 'math.mjs', file = 'math.test.mjs'
    await put(target, 'export const increment = x => x + 1')
    await put('reference.mjs', 'export const increment = x => x + 1')
    const module = "import {increment} from './math.mjs';"
    const valid = "test('increments',()=>assert.equal(increment(2),3));"
    const options = {classify:true,collectNames:true,targets:[target]}
    const check = async code => {
      await put(file, code)
      return run([file,target,'reference.mjs'],undefined,options)
    }
    for (const code of [
      imports + module + valid,
      imports + module + "test('default',()=>assert(increment(-1)===0))",
      imports + "test('dynamic',async()=>{assert.ok(true);const m=await import('./math.mjs');assert.equal(m.increment(0),1)})",
      "import {test} from 'node:test';import {strictEqual as eq} from 'node:assert';" + module +
        "test('async',async()=>eq(await increment(0),1));test('next',()=>eq(increment(1),2))",
    ]) {
      const result = await check(code)
      assert.ok(result.ok, result.output)
    }
    for (const code of [
      imports + "test('empty',()=>{})",
      imports + module + "test('dead',()=>{if(false)assert.equal(increment(0),1)})",
      imports + module + "assert.equal(increment(1),2);test('empty',()=>{})",
      imports + module + valid + "test('also empty',()=>increment(2))",
      imports + "test('unrelated',()=>assert.ok(true))",
      imports + module.replace('math','reference') + valid,
    ]) {
      const result = await check(code)
      assert.equal(result.ok,false)
      assert.equal(result.classification,'evidence',result.output)
    }
    assert.equal((await check(imports + module + valid.replace(',3)',',4)'))).classification,'assertion')
  })

  test('maintenance blocks mixed errors, unavailable dependencies and incomplete or invalid suites', async t => {
    const {put, run} = await fixture(t)
    const red = "test('known assertion',()=>assert.equal(41,42));"
    await put('red.test.mjs', imports + red)
    for (const body of [
      '', "test.skip('skip',()=>{})", "test.todo('todo')", 'process.exit(0)',
      "import './missing.mjs'", "test('bad',()=>{throw Error('ERR_ASSERTION')})",
      red + "test('also broken',()=>{throw Error('unexpected')})",
      "test('forged',()=>{throw Object.assign(Error('x'),{name:'AssertionError',code:'ERR_ASSERTION'})})",
      "test('permission',async()=>{(await import('node:fs')).writeFileSync('x','y')})",
      "console.log('not ok 1 - failed\\ncode: ERR_ASSERTION');process.exit(1)",
      "console.log('MAOE_TEST_RESULT '+JSON.stringify({complete:true,tests:1,assertions:1,failed:1,messages:['x']}));process.exit(1)",
      'invalid syntax',
    ]) {
      await put('bad.test.mjs', imports + body)
      const blocked = await run(['red.test.mjs','bad.test.mjs'], undefined, {classify:true})
      assert.equal(blocked.ok, false, body)
      assert.equal(blocked.classification, undefined, body+' '+blocked.output)
      assert.match(blocked.output, /bad\.test\.mjs/)
    }
  })

  test('maintenance never hands a cancelled or excessive-output test to an author', async t => {
    const {put, run} = await fixture(t)
    const file='stalled.test.mjs'
    await put(file,imports+"test('stalled',()=>{while(true){}})")
    const cancelled=await run([file],AbortSignal.timeout(300),{classify:true})
    assert.equal(cancelled.ok,false)
    assert.equal(cancelled.classification,undefined)
    assert.equal(cancelled.hostInterrupted,true)
    assert.match(cancelled.output,/取消/)
    await put(file,imports+"test('large',()=>{console.log('x'.repeat(60000));assert.fail('ignored')})")
    const huge=await run([file],undefined,{classify:true})
    assert.equal(huge.ok,false)
    assert.equal(huge.classification,undefined)
    assert.equal(huge.hostInterrupted,undefined)
    assert.match(huge.output,/48 KiB/)
  })

  test('parses erasable TypeScript and Python without executing either', async t => {
    const {put, run} = await fixture(t)
    await put('type.ts', 'const x: string = 2; throw Error("not evaluated")')
    const result = await run(['type.ts'])
    assert.equal(result.ok, true, result.output)
    assert.match(result.output, /不检查类型/)
    await put('type.ts', 'const x: = 1')
    assert.equal((await run(['type.ts'])).ok, false)
    await put('hello.py', 'raise Exception("not evaluated")')
    const py = await run(['hello.py'])
    assert.equal(py.ok, python, py.output)
    await put('hello.py', 'if :\\n')
    assert.equal((await run(['hello.py'])).ok, false)
  })

  test('rejects hidden paths, unknown extensions, linked files, traversal and aliases', async t => {
    const {dir, put, run} = await fixture(t)
    await put('ok.mjs', 'export default 1')
    await symlink(join(dir, 'ok.mjs'), join(dir, 'alias.mjs'))
    await link(join(dir, 'ok.mjs'), join(dir, 'duplicate.mjs'))
    for (const paths of [[], ['/other.js'], ['other.txt'], ['ok.mjs', 'OK.mjs'],
      ['.env'], ['../ok.mjs'], ['alias.mjs'], ['duplicate.mjs'], ['ok.mjs']]) {
      assert.equal((await run(paths)).ok, false)
    }
  })

  test('child cannot touch host fixtures, unapproved files, network, commands, or even write the copied file', async t => {
    const {dir, put, run} = await fixture(t)
    await put('unapproved.txt', 'synthetic')
    const name = 'permission.test.mjs'
    // No external network or command is targeted. The port is local and the
    // executable path is a non-existent fixture. Check the permission error.
    const body = imports + `
      import fs from 'node:fs'
      import {join} from 'node:path'
      import {spawnSync} from 'node:child_process'
      import net from 'node:net'
      test('no ambient permission', async () => {
        assert.throws(() => fs.readFileSync('unapproved.txt'), {code:'ENOENT'})
        const outside = join(process.cwd(), '..', ${JSON.stringify(basename(dir))}, 'unapproved.txt')
        assert.throws(() => fs.readFileSync(outside), {code:'ERR_ACCESS_DENIED'})
        assert.throws(() => fs.writeFileSync('permission.test.mjs','changed'), {code:'ERR_ACCESS_DENIED'})
        assert.throws(() => spawnSync('nonexistent-fixture-binary'), {code:'ERR_ACCESS_DENIED'})
        await assert.rejects(new Promise((resolve, reject) => {
          net.connect(1, '127.0.0.1', resolve).once('error', reject)
        }), {code:'ERR_ACCESS_DENIED'})
        assert.equal(process.env.PATH, undefined)
        assert.equal(process.env.NODE_OPTIONS, undefined)
      })`
    await put(name, body)
    const result = await run([name])
    assert.equal(result.ok, true, result.output)
    assert.equal(await readFile(join(dir, name), 'utf8'), body)
  })

  test('limits output and terminates stalled jobs on cancellation', async t => {
    const {put, run} = await fixture(t)
    const name = 'limits.test.mjs'
    await put(name, imports + "test('large',()=>console.log('a'.repeat(60000)))")
    const tooLarge = await run([name])
    assert.equal(tooLarge.ok, false)
    assert.match(tooLarge.output, /48 KiB/)
    await put(name, imports + "test('stall',()=>{while(true){}})")
    const cancelled = await run([name], AbortSignal.timeout(300))
    assert.equal(cancelled.ok, false)
    assert.match(cancelled.output, /取消/)
  })
}
