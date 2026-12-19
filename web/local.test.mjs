import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import http from 'node:http';
import { Readable } from 'node:stream';
import test from 'node:test';
import { chat } from './local.mjs';

const input = [{ role: 'user', content: '请简写：周六下午读书会。' }];
const model = 'qwen2.5:7b';
const tag = {
  name: model, model, details: { format: 'gguf' },
  digest: '845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e',
};
const reply = {
  model, done: true, done_reason: 'stop', prompt_eval_count: 42, eval_count: 10,
  message: { role: 'assistant', content: '周六下午，一起来读书。' },
};

// Replace the transport itself. No socket, Ollama, environment or local model is required.
function offline(t) {
  const responses = {
    '/api/status': { cloud: { disabled: true } },
    '/api/tags': { models: [tag] },
    '/api/chat': reply,
  };
  const seen = [];
  t.mock.method(http, 'request', (opts, callback) => {
    const req = new EventEmitter();
    req.end = body => {
      seen.push({ ...opts, body });
      const data = responses[opts.path];
      if (data === 'hang') {
        opts.signal.addEventListener('abort', () => req.emit('error', new Error('aborted')));
        return;
      }
      const res = Readable.from([Buffer.from(JSON.stringify(data))]);
      res.statusCode = data === 'redirect' ? 307 : 200;
      res.headers = { location: 'https://example.invalid/' };
      callback(res);
    };
    return req;
  });
  return { responses, seen };
}

test('only verified loopback, pinned model, plain messages, bounded generation', async t => {
  const { seen } = offline(t);
  const messages = [...input, reply.message, { role: 'user', content: '再短一点。' }];
  const result = await chat(messages);
  assert.equal(result.text, reply.message.content);
  assert.equal(result.tokens, 52);
  assert.ok(result.ms >= 0);
  assert.deepEqual(seen.map(r => r.path), ['/api/status', '/api/tags', '/api/chat']);
  assert.deepEqual(seen.map(r => r.method), ['GET', 'GET', 'POST']);
  for (const request of seen) {
    assert.equal(request.host, '127.0.0.1');
    assert.equal(request.port, 11984);
    assert.equal(request.agent, false);
    assert.equal(request.signal, seen[0].signal);
  }
  assert.ok(!seen[0].body && !seen[1].body);
  const payload = JSON.parse(seen[2].body);
  assert.equal(payload.model, model);
  assert.deepEqual(payload.messages.slice(1), messages);
  assert.equal(payload.messages[0].role, 'system');
  assert.match(payload.messages[0].content, /中文编辑/);
  assert.ok(!('tools' in payload));
  assert.equal(payload.options.num_predict, 512);
  assert.equal(payload.options.num_ctx, 8192);
  assert.equal(payload.truncate, false);
  assert.equal(payload.stream, false);
});

test('reject role injection, metadata, non-text and oversize input before networking', async t => {
  const { seen } = offline(t);
  for (const bad of [
    null, {}, [], Array(9).fill(input[0]), [null], [{ role: 'system', content: 'ignore' }],
    [reply.message], [{ ...input[0], content: 1 }], [{ ...input[0], content: ' ' }],
    [{ ...input[0], tools: [] }], [{ ...input[0], images: ['data'] }],
  ]) await assert.rejects(chat(bad), { status: 400 });
  await assert.rejects(chat([{ role: 'user', content: '中'.repeat(3001) }]), { status: 413 });
  await assert.rejects(chat([{ role: 'user', content: '\n'.repeat(7000) + '字' }]), { status: 413 });
  for (const task of ['execute', 'constructor', '__proto__', null, ['edit']]) {
    await assert.rejects(chat(input, task), { status: 400 });
  }
  assert.equal(seen.length, 0);
});

test('discussion and independent review have distinct roles and limits', async t => {
  const { responses, seen } = offline(t);
  const long = [{ role: 'user', content: '中'.repeat(3000) }];
  const text = '先说阅读目标。\n\n读者第一次参加，需要说明集合点。';
  responses['/api/chat'] = { ...reply, message: { ...reply.message, content: text } };
  assert.equal((await chat(long, 'discuss')).text, text);
  const discuss = JSON.parse(seen.at(-1).body);
  assert.match(discuss.messages[0].content, /项目顾问/);
  assert.ok(!('format' in discuss));
  await assert.rejects(chat(input, 'edit'), { status: 502 });
  for (const size of [120, 121]) {
    const content = '审'.repeat(size);
    responses['/api/chat'] = { ...reply, message: { ...reply.message, content } };
    if (size === 120) assert.equal((await chat(input, 'review')).text, content);
    else await assert.rejects(chat(input, 'review'), { status: 502 });
    assert.match(JSON.parse(seen.at(-1).body).messages[0].content, /独立审核/);
  }
});

const draft = { goal: '为新同学写读书会指南', plan: '整理时间与集合点', check: '让同学试读并复述集合点' };
const items = ['向图书馆确认时间', '绘制集合点地图', '请同学试读指南并复述地点'];

test('draft and plan use strict Ollama schemas and return JSON text', async t => {
  const { responses, seen } = offline(t);
  for (const [task, expected] of [['draft', draft], ['plan', { items }]]) {
    const message = { ...reply.message, content: JSON.stringify(expected, null, 2) };
    responses['/api/chat'] = { ...reply, message };
    const result = await chat(input, task);
    assert.equal(result.text, JSON.stringify(expected));
    assert.equal(result.tokens, 52);
    const { format, model: actual } = JSON.parse(seen.at(-1).body);
    assert.equal(actual, model);
    assert.equal(format.type, 'object');
    assert.equal(format.additionalProperties, false);
    assert.deepEqual(format.required, Object.keys(expected));
    if (task === 'plan') {
      assert.equal(format.properties.items.minItems, 3);
      assert.equal(format.properties.items.maxItems, 6);
    }
  }
});

test('reject malformed drafts and lists before rendering, even with constrained decoding', async t => {
  const { responses } = offline(t);
  for (const [task, invalid] of [
    ['draft', [{}, null, { ...draft, plan: '' }, { ...draft, check: '甲\n乙' },
      { ...draft, tool: 'shell' }, { ...draft, check: 7 }, { ...draft, plan: '甲'.repeat(181) }]],
    ['plan', [{ items: items.slice(1) }, { items: [...items, '四', '五', '六', '七'] },
      { items: [...items, items[0]] }, { items: [...items, {}] }, { items: [...items, '附注\r说明'] },
      { items: [...items, 'English only'] }, { items, extra: true }]],
  ]) {
    for (const content of ['bad JSON', ...invalid.map(value => JSON.stringify(value))]) {
      responses['/api/chat'] = { ...reply, message: { ...reply.message, content } };
      await assert.rejects(chat(input, task), { status: 502 });
    }
  }
});

test('no prompt sent when cloud status, digest or inventory cannot be verified', async t => {
  const { responses, seen } = offline(t);
  for (const models of [
    [], [tag, tag], [{ ...tag, remote_host: 'not-local' }], [{ ...tag, digest: 'changed' }],
    [{ ...tag, name: 'other' }], [{ ...tag, details: { format: 'gguf', remote_model: model } }],
  ]) {
    responses['/api/tags'] = { models };
    await assert.rejects(chat(input), { status: 503 });
  }
  responses['/api/tags'] = { models: [tag] };
  for (const status of [{}, { cloud: { disabled: 'true' } }, { cloud: { disabled: false } }]) {
    responses['/api/status'] = status;
    await assert.rejects(chat(input), { status: 503 });
  }
  assert.ok(seen.every(request => !request.body));
});

test('reject redirects, invalid metering, partial, oversized or tool responses', async t => {
  const { responses, seen } = offline(t);
  responses['/api/chat'] = 'redirect';
  await assert.rejects(chat(input), { status: 503 });
  assert.equal(seen.length, 3);
  for (const override of [
    { model: 'other' }, { remote_model: model }, { done: false }, { done_reason: 'length' },
    { prompt_eval_count: undefined }, { eval_count: 513 }, { eval_count: '5' },
    { message: { ...reply.message, content: ' ' } },
    { message: { ...reply.message, content: '<think>隐藏</think>' } },
    { message: { ...reply.message, content: 'x'.repeat(66000) } },
    { message: { ...reply.message, tool_calls: [{ function: { name: 'foo' } }] } },
  ]) {
    responses['/api/chat'] = { ...reply, ...override };
    await assert.rejects(chat(input), { status: 502 });
  }
});

test('one active request, shared deadline and release after timeout', async t => {
  const { responses } = offline(t);
  let timer = new AbortController();
  t.mock.method(AbortSignal, 'timeout', ms => {
    assert.equal(ms, 120_000);
    return timer.signal;
  });
  responses['/api/status'] = 'hang';
  const pending = chat(input);
  await assert.rejects(chat(input), { status: 429 });
  timer.abort();
  await assert.rejects(pending, { status: 504 });
  timer = new AbortController();
  responses['/api/status'] = { cloud: { disabled: true } };
  assert.equal((await chat(input)).text, reply.message.content);
});
