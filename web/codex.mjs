// Codex CLI JSONL. Use its ChatGPT login, never an API client or shared thread.
import childProcess from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdir, mkdtemp, rm, symlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import {accountHome} from './account-link.mjs'
import { join } from 'node:path';

const MODEL = 'gpt-6.3-astra';
// The standalone installation can predate the model catalog shipped with ChatGPT.
// Select one client before probing. Never retry with another client or model.
const DESKTOP = '/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex';
const CLI = process.platform === 'darwin' && existsSync(DESKTOP) ? DESKTOP : 'codex';
const DISABLED = [
  'shell_tool', 'unified_exec', 'shell_snapshot', 'code_mode', 'code_mode_host',
  'apps', 'plugins', 'remote_plugin', 'hooks', 'browser_use', 'in_app_browser',
  'image_generation', 'view_image', 'multi_agent', 'multi_agent_v2', 'memories',
  'skill_search', 'skill_mcp_dependency_install', 'tool_suggest', 'sleep_tool',
  'standalone_web_search', 'unbounded_connection_retries',
];
const SETTINGS = [
  'model_provider="openai"', 'approval_policy="never"',
  'web_search="disabled"', 'agents.enabled=false', 'tools.update_plan.enabled=false',
  'tools.experimental_request_user_input.enabled=false',
  'project_doc_max_bytes=0', 'skills.bundled.enabled=false', 'cloud.skills.enabled=false',
  'history.persistence="none"', 'mcp_servers={}', 'analytics.enabled=false',
  'memories.use_memories=false', 'memories.generate_memories=false',
  'developer_instructions="Review only the supplied text. Never use tools, files, search or external actions. Return only the requested final answer in plain text, without progress messages."',
];
const ARGS = [
  '--no-daemon', 'exec', '--strict-config', '--ignore-user-config', '--ignore-rules',
  '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only', '--json', '--color', 'never',
  '--enable', 'skip_host_skill_discovery',
  ...DISABLED.flatMap(key => ['--disable', key]),
  ...SETTINGS.flatMap(value => ['-c', value]),
];

function failure(code) {
  return Object.assign(new Error('Codex 未返回可核验的会审结果。'), { code });
}

function classify(detail) {
  if (/\b(401|403)\b|not logged in|unauthorized|authentication|sign in/i.test(detail)) return 'AUTH';
  if (/\b429\b|rate limit|usage limit|quota/i.test(detail)) return 'LIMIT';
  if (/timeout|timed out/i.test(detail)) return 'TIMEOUT';
  if (/network|reconnect|connection|stream disconnected|error sending request|\b50[0234]\b/i.test(detail)) return 'NETWORK';
  return 'UNAVAILABLE';
}

// An absent count (including the CLI's all-zero default) is not a free completion.
// Cached tokens and reasoning are already included in their respective totals.
function count(value) {
  return Number.isSafeInteger(value) && value > 0 ? value : null;
}

function transcript(deep) {
  let stage = 'thread.started';
  let text;
  let result;
  function receive(line) {
    let event;
    try {
      event = JSON.parse(line);
    } catch {
      throw failure('PROTOCOL');
    }
    // In 0.162.1 these specific startup warnings use error-shaped items before
    // turn.started. Only those known warnings may precede a complete turn.
    if (stage === 'turn.started' && event?.type === 'item.completed' &&
        event.item?.type === 'error' &&
        /^(Under-development features enabled: |Code Mode is unavailable because code-mode host is disabled\. Code mode will fail closed|Model metadata for `gpt-[a-z0-9.-]+` not found\. Defaulting to fallback metadata)/.test(event.item.message)) return;
    if (event?.type === 'error' || event?.type === 'turn.failed') {
      throw failure(classify(event.message ?? event.error?.message));
    }
    if (stage === 'turn.completed' && ['item.started', 'item.updated', 'item.completed'].includes(event?.type)) {
      const item = event.item;
      if (item?.type === 'error') throw failure(classify(item.message));
      if (item?.type === 'reasoning') return;
      if (item?.type !== 'agent_message') throw failure('TOOL_DENIED');
      if (event.type !== 'item.completed') return;
      if (typeof item.text !== 'string' || !item.text.trim()) throw failure('PROTOCOL');
      if (Buffer.byteLength(item.text) > (deep ? 64 * 1024 : 8192)) throw failure('LIMIT');
      text = item.text.trim();
      return;
    }
    if (!stage || event?.type !== stage) throw failure('PROTOCOL');
    if (stage === 'thread.started' && typeof event.thread_id === 'string' && event.thread_id) {
      stage = 'turn.started';
    } else if (stage === 'turn.started') {
      stage = 'turn.completed';
    } else if (stage === 'turn.completed' && text) {
      stage = null;
      // exec reports usage but no attested response model. Never echo the requested model here.
      result = { text, model: null, input: count(event.usage?.input_tokens), output: count(event.usage?.output_tokens) };
    } else {
      throw failure('PROTOCOL');
    }
  }
  return { receive, finish() {
    if (!result) throw failure('PROTOCOL');
    return result;
  } };
}

// Follow macOS's active local HTTP CONNECT configuration for the CLI only.
// Do not inherit proxy strings, credentials, command hooks or NODE_OPTIONS.
function systemProxy() {
  if (process.platform !== 'darwin') return {};
  try {
    const settings = childProcess.execFileSync('/usr/sbin/scutil', ['--proxy'], {
      encoding: 'utf8', timeout: 2000, env: {}, stdio: ['ignore','pipe','ignore']
    });
    if (!/^\s*HTTPSEnable : 1\s*$/m.test(settings) ||
        !/^\s*HTTPSProxy : 127\.0\.0\.1\s*$/m.test(settings)) return {};
    const port = Number(settings.match(/^\s*HTTPSPort : (\d+)\s*$/m)?.[1]);
    if (port>=1 && port<=65535) return {HTTPS_PROXY:'http://127.0.0.1:'+port};
  } catch { /* system proxy unavailable */ }
  return {};
}
// A separate process group lets cancellation also stop the native child of the npm launcher.
function run(base, args, prompt, signal, deep) {
  if (signal.aborted) throw failure('TIMEOUT');
  return new Promise((resolve, reject) => {
    const child = childProcess.spawn(CLI, args, {
      cwd:join(base,'work'), shell: false, detached: true, stdio: ['pipe', 'pipe', 'pipe'],
      env: { ...systemProxy(), HOME:join(base,'home'), CODEX_HOME:join(base,'profile'), PATH: '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin' },
    });
    const log = prompt ? transcript(deep) : null;
    let stdout = '';
    let stderr = '';
    let bytes = 0;
    let stopped = false;
    function stop(code) {
      if (stopped) return;
      stopped = true;
      signal.removeEventListener('abort', abort);
      try {
        if (child.pid) process.kill(-child.pid, 'SIGKILL');
        else child.kill('SIGKILL');
      } catch { /* exited concurrently */ }
      reject(failure(code));
    }
    const abort = () => stop('TIMEOUT');
    signal.addEventListener('abort', abort, { once: true });
    child.once('error', () => stop('UNAVAILABLE'));
    child.stdin.once('error', () => stop('UNAVAILABLE'));
    for (const pipe of [child.stdout, child.stderr]) {
      pipe.once('error', () => stop('PROTOCOL'));
      pipe.setEncoding('utf8');
      pipe.on('data', chunk => {
        if (stopped) return;
        bytes += Buffer.byteLength(chunk);
        if (bytes > 192 * 1024) return stop('LIMIT');
        if (pipe === child.stderr) {
          stderr += chunk;
          if (log && /reconnecting\.{3}|retrying request/i.test(stderr)) stop('NETWORK');
          return;
        }
        stdout += chunk;
        if (!log) return;
        const lines = stdout.split('\n');
        stdout = lines.pop();
        try {
          for (const line of lines) if (line.trim()) log.receive(line);
        } catch (error) {
          stop(error.code || 'PROTOCOL');
        }
      });
    }
    child.once('close', code => {
      if (stopped) return;
      stopped = true;
      signal.removeEventListener('abort', abort);
      if (!log) {
        // 'login status' is a local check. Discard the whole diagnostic, including any masked key.
        if (code === 0 && /^(?:Logged in using ChatGPT)\s*$/im.test(stderr + '\n' + stdout)) resolve();
        else reject(failure('AUTH'));
        return;
      }
      if (code !== 0) return reject(failure(classify(stderr)));
      try {
        if (stdout.trim()) log.receive(stdout);
        resolve(log.finish());
      } catch (error) {
        reject(error);
      }
    });
    child.stdin.end(prompt);
  });
}

async function isolated({ prompt, model, signal, deep } = {}) {
  if (signal?.aborted) throw failure('TIMEOUT');
  let cwd;
  try {
    cwd = await mkdtemp(join(tmpdir(), 'maoe-codex-'));
    // --ignore-user-config alone still allows the real global AGENTS.md.
    // Give the official CLI only its own login, no instructions or old sessions.
    for(const sub of ['work','home','profile']) await mkdir(join(cwd,sub),{mode:0o700});
    await symlink(join(accountHome(),'.codex','auth.json'),join(cwd,'profile','auth.json'));
    const deadline = ms => signal
      ? AbortSignal.any([signal, AbortSignal.timeout(ms)]) : AbortSignal.timeout(ms);
    await run(cwd, ['login', 'status'], undefined, deadline(5000));
    if (prompt) {
      const effort = deep ? 'high' : 'low';
      const args = [...ARGS, '-c', `model_reasoning_effort="${effort}"`, '--model', model, '-'];
      return await run(cwd, args, prompt, deadline(deep ? 540_000 : 60_000), deep);
    }
  } finally {
    if (cwd) await rm(cwd, { recursive: true, force: true });
  }
}

export async function probeCodex() {
  const ready = await isolated().then(() => true, () => false);
  return { ready, model: MODEL, via: CLI === DESKTOP ? 'Codex CLI · ChatGPT 桌面版' : 'Codex CLI · ChatGPT' };
}

export async function callCodex({ prompt, model = MODEL, signal, deep = false } = {}) {
  if (typeof prompt !== 'string' || !prompt.trim() || prompt.includes('\0') ||
      typeof model !== 'string' || !/^gpt-[a-z0-9][a-z0-9.-]{0,63}$/.test(model)) {
    throw failure('PROTOCOL');
  }
  if (typeof deep !== 'boolean') throw failure('PROTOCOL');
  if (Buffer.byteLength(prompt) > (deep ? 48 * 1024 : 24_576)) throw failure('LIMIT');
  try {
    return await isolated({ prompt, model, signal, deep });
  } catch (error) {
    const known = ['AUTH', 'TIMEOUT', 'UNAVAILABLE', 'PROTOCOL', 'TOOL_DENIED', 'LIMIT', 'NETWORK'];
    throw failure(known.includes(error?.code) ? error.code : 'UNAVAILABLE');
  }
}
