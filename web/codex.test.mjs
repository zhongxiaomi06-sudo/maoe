import assert from 'node:assert/strict';
import childProcess from 'node:child_process';
import { EventEmitter } from 'node:events';
import { existsSync, readdirSync } from 'node:fs';
import { PassThrough } from 'node:stream';
import test from 'node:test';
import { callCodex, probeCodex } from './codex.mjs';

const request = { prompt: '请审核这份读书会邀请。Reply briefly.' };
const thread = { type: 'thread.started', thread_id: 'synthetic' };
const start = { type: 'turn.started' };
const item = (type, text) => ({ type: 'item.completed', item: { type, text } });
const answer = item('agent_message', ' 请写明时间。 ');
const complete = { type: 'turn.completed', usage: {
  input_tokens: 101, cached_input_tokens: 20, output_tokens: 27, reasoning_output_tokens: 11,
} };
const events = (...rows) => rows.map(row => JSON.stringify(row)).join('\n') + '\n';

// No real process, credentials, network or inference, including probe and failure tests.
function stub(t) {
  const fake = {
    status: 'Logged in using ChatGPT\n',
    result: events(thread, start, item('reasoning', 'private'), answer, complete),
    code: 0, calls: [], stopped: 0,
  };
  t.mock.method(childProcess, 'spawn', (cmd, args, options) => {
    const child = Object.assign(new EventEmitter(), {
      stdin: new PassThrough(), stdout: new PassThrough(), stderr: new PassThrough(),
      kill() { fake.stopped++; queueMicrotask(() => child.emit('close', null)); },
    });
    const call = { cmd, args, options, files: readdirSync(options.cwd), stdin: '' };
    fake.calls.push(call);
    child.stdin.on('data', chunk => { call.stdin += chunk; });
    child.stdin.on('finish', () => {
      if (args.includes('login')) {
        child.stderr.write(fake.status);
        child.emit('close', 0);
        return;
      }
      if (fake.hang) return fake.hang();
      if (fake.error) return child.emit('error', new Error('secret'));
      child.stderr.write(fake.stderr ?? 'diagnostic containing private values');
      const bytes = Buffer.from(fake.result);
      for (let i = 0; i < bytes.length; i += 7) child.stdout.write(bytes.subarray(i, i + 7));
      child.emit('close', fake.code);
    });
    return child;
  });
  return fake;
}

test('probe is status only and requires ChatGPT, with no API-key fallback', async t => {
  const fake = stub(t);
  const probe = await probeCodex();
  assert.equal(probe.ready, true);
  assert.equal(probe.model, 'gpt-6.3-astra');
  assert.ok(probe.via.includes('Codex'));
  fake.status = 'Logged in using an API key - private';
  assert.equal((await probeCodex()).ready, false);
  await assert.rejects(callCodex(request), { code: 'AUTH' });
  assert.ok(fake.calls.every(call => call.args.includes('status') && !call.stdin));
});

test('empty disposable cwd, bounded execution, no inherited tokens, text and usage only', async t => {
  const fake = stub(t);
  assert.deepEqual(await callCodex(request), {
    text: '请写明时间。', model: null, input: 101, output: 27,
  });
  assert.equal(fake.calls.length, 2);
  const { cmd, args, options, stdin, files } = fake.calls.at(-1);
  const desktop = '/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex';
  assert.equal(cmd, process.platform === 'darwin' && existsSync(desktop) ? desktop : 'codex');
  assert.equal(fake.calls[0].cmd, cmd);
  assert.equal(args[args.indexOf('--model') + 1], 'gpt-6.3-astra');
  assert.deepEqual(files, []);
  assert.equal(existsSync(options.cwd), false);
  assert.equal(options.shell, false);
  assert.deepEqual(Object.keys(options.env).filter(k=>k!=='HTTPS_PROXY').sort(), ['CODEX_HOME','HOME', 'PATH']);
  assert.ok(options.env.CODEX_HOME.endsWith('/profile'));
  assert.equal(existsSync(options.env.CODEX_HOME),false);
  if (options.env.HTTPS_PROXY) assert.match(options.env.HTTPS_PROXY,/^http:\/\/127\.0\.0\.1:\d+$/);
  assert.ok(stdin.includes(request.prompt));
  assert.ok(!args.join(' ').includes(request.prompt));
  assert.equal(args.at(-1), '-');
  for (const flag of ['--ignore-user-config', '--ignore-rules', '--ephemeral', '--no-daemon',
    '--strict-config', '--json', 'read-only', 'model_reasoning_effort="low"', 'web_search="disabled"',
    'mcp_servers={}', 'project_doc_max_bytes=0', 'skills.bundled.enabled=false',
    'tools.update_plan.enabled=false', 'tools.experimental_request_user_input.enabled=false']) {
    assert.ok(args.includes(flag), flag);
  }
  for (const key of ['apps', 'plugins', 'hooks', 'shell_tool', 'multi_agent', 'memories', 'view_image']) {
    assert.equal(args[args.indexOf(key) - 1], '--disable', key);
  }
});

test('deep research asks the isolated client for high effort, preserving strict input and output limits', async t => {
  const fake = stub(t);
  const prompt = '读'.repeat(16384);
  const response = '答'.repeat(6000);
  fake.result = events(thread, start, item('agent_message', response), complete);
  await assert.rejects(callCodex({prompt, deep: 'high'}), {code: 'PROTOCOL'});
  await assert.rejects(callCodex({prompt: prompt + 'x', deep: true}), {code: 'LIMIT'});
  assert.equal(fake.calls.length, 0);
  const result = await callCodex({prompt, deep: true});
  assert.equal(result.text, response);
  assert.equal(result.model, null);
  const {args, stdin} = fake.calls.at(-1);
  assert.equal(stdin, prompt);
  assert.ok(args.includes('model_reasoning_effort="high"'));
  assert.ok(!args.includes('model_reasoning_effort="low"'));
  assert.ok(args.includes('web_search="disabled"') && args.includes('read-only'));
  fake.result = events(thread, start, item('agent_message', '答'.repeat(22000)), complete);
  await assert.rejects(callCodex({prompt, deep: true}), {code: 'LIMIT'});
});

test('bound diagnostics too, stop reconnects, never include diagnostics in errors', async t => {
  const fake = stub(t);
  for (const [stderr, code] of [
    ['private'.repeat(30_000), 'LIMIT'],
    ['Reconnecting... private', 'NETWORK'],
  ]) {
    fake.stderr = stderr;
    await assert.rejects(callCodex(request), e => e.code === code && !e.message.includes('private'));
  }
  assert.equal(fake.stopped, 2);
  assert.equal(fake.calls.filter(c => c.args.includes('exec')).length, 2);
});

test('missing or default usage stays unknown, requested model is not evidence', async t => {
  const fake = stub(t);
  fake.result = events(thread, start, answer, { type: 'turn.completed', usage: { input_tokens: 0 } });
  const reply = await callCodex({ ...request, model: 'gpt-5.4' });
  assert.deepEqual(reply, { text: '请写明时间。', model: null, input: null, output: null });
  assert.ok(fake.calls.at(-1).args.includes('gpt-5.4'));
});

test('stop on any tool, malformed lifecycle, or size violation, never return partial data', async t => {
  const fake = stub(t);
  for (const [result, code] of [
    ...['command_execution', 'mcp_tool_call', 'file_change', 'web_search', 'collab_tool_call', 'new_tool']
      .map(type => [events(thread, start, { type: 'item.started', item: { type } }, answer, complete), 'TOOL_DENIED']),
    ['private text', 'PROTOCOL'], [events(thread, start, answer), 'PROTOCOL'],
    [events(thread, start, start, answer, complete), 'PROTOCOL'],
    [events(thread, start, complete), 'PROTOCOL'],
    [events(thread, start, answer, complete, start), 'PROTOCOL'],
    [events(thread, start, item('agent_message', 'A'.repeat(9000)), complete), 'LIMIT'],
    [events(thread, start, { type: 'error', message: '401 private' }), 'AUTH'],
    [events(thread, start, { type: 'turn.failed', error: { message: 'network private' } }), 'NETWORK'],
  ]) {
    fake.result = result;
    await assert.rejects(callCodex(request), e => e.code === code && !e.message.includes('private'));
  }
});

test('invalid input, cancellation, nonzero exit and spawn failure all fail closed without retries', async t => {
  const fake = stub(t);
  await assert.rejects(callCodex({ ...request, model: '--search' }), { code: 'PROTOCOL' });
  await assert.rejects(callCodex({ prompt: '读'.repeat(10000) }), { code: 'LIMIT' });
  await assert.rejects(callCodex({ ...request, signal: AbortSignal.abort() }), { code: 'TIMEOUT' });
  assert.equal(fake.calls.length, 0);
  const controller = new AbortController();
  fake.hang = () => controller.abort();
  await assert.rejects(callCodex({ ...request, signal: controller.signal }), { code: 'TIMEOUT' });
  assert.equal(fake.stopped, 1);
  fake.hang = null;
  fake.code = 1;
  await assert.rejects(callCodex(request), { code: 'UNAVAILABLE' });
  fake.error = true;
  await assert.rejects(callCodex(request), e => e.code === 'UNAVAILABLE' && !e.message.includes('secret'));
  assert.equal(fake.calls.filter(c => c.args.includes('exec')).length, 3);
});
