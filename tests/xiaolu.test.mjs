// 小鹭状态栏脚本的测试：喂假的 stdin，看输出的台词。家目录是临时目录，所以没有 claude-hud，只出小鹭一行。
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const SCRIPT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'claude', 'statusline-xiaolu.mjs');
const TIME_STATES = ['night', 'lunch', 'dinner', 'firstOfDay'];

// 默认关掉跟钟点有关的状态，免得结果随跑测试的时间变
function run(data, config = { off: TIME_STATES }) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'xiaolu-home-'));
  const env = { ...process.env, HOME: home, TMPDIR: home, COLUMNS: '120' };
  delete env.XIAOLU_CONFIG;
  if (config !== null) {
    fs.mkdirSync(path.join(home, '.claude'), { recursive: true });
    const file = path.join(home, '.claude', 'xiaolu.config.json');
    fs.writeFileSync(file, typeof config === 'string' ? config : JSON.stringify(config));
  }
  const res = spawnSync(process.execPath, [SCRIPT], { input: JSON.stringify(data), env, encoding: 'utf8' });
  assert.equal(res.status, 0, res.stderr);
  return res.stdout.replace(/\x1b\[[0-9;]*m/g, '').trim();
}

const session = (extra = {}) => ({ session_id: 'test-session', ...extra });
const transcript = (rows) => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'xiaolu-tr-')), 't.jsonl');
  fs.writeFileSync(file, rows.map((r) => JSON.stringify(r)).join('\n') + '\n');
  return file;
};

test('fresh session uses a default line and the default name', () => {
  const out = run(session({ context_window: { used_percentage: 5 } }));
  assert.match(out, /^小鹭 \S+ (元气满满|今天也加油|来吧，开工)$/);
});

test('limits and context come before everything else', () => {
  assert.match(run(session({ rate_limits: { five_hour: { used_percentage: 95 } }, context_window: { used_percentage: 85 } })), /力竭了$/);
  assert.match(run(session({ context_window: { used_percentage: 85 } })), /脑子快装满了$/);
  assert.match(run(session({ rate_limits: { seven_day: { used_percentage: 90 } } })), /这周额度快用完了$/);
  assert.match(run(session({ context_window: { used_percentage: 55 } })), /有点撑了$/);
  assert.match(run(session({ context_window: { used_percentage: 25 } })), /(认真干活中|稳稳推进)$/);
});

test('reads the transcript tail for a running tool and for an error', () => {
  const running = transcript([{ message: { content: [{ type: 'tool_use', id: 'a', name: 'Bash' }] } }]);
  assert.match(run(session({ transcript_path: running })), /在跑 Bash$/);
  const failed = transcript([
    { message: { content: [{ type: 'tool_use', id: 'a', name: 'Bash' }] } },
    { message: { content: [{ type: 'tool_result', tool_use_id: 'a', is_error: true }] } },
  ]);
  assert.match(run(session({ transcript_path: failed })), /绷不住了，报错了$/);
});

test('config changes the name and lines, a string or a list', () => {
  const out = run(session({ rate_limits: { five_hour: { used_percentage: 95 } } }),
    { off: TIME_STATES, name: '阿鹭', lines: { quota5h: '没电了' } });
  assert.match(out, /^阿鹭 \S+ 没电了$/);
  const tool = transcript([{ message: { content: [{ type: 'tool_use', id: 'a', name: 'Read' }] } }]);
  assert.match(run(session({ transcript_path: tool }), { off: TIME_STATES, lines: { tool: ['{tool} 中'] } }), /Read 中$/);
});

test('off skips a state and falls through to the next one', () => {
  const data = session({ rate_limits: { five_hour: { used_percentage: 95 } }, context_window: { used_percentage: 85 } });
  assert.match(run(data, { off: [...TIME_STATES, 'quota5h'] }), /脑子快装满了$/);
});

test('time windows come from config and may cross midnight', () => {
  const allDay = { off: ['lunch', 'dinner', 'firstOfDay'], night: ['00:00', '23:59'] };
  const out = run(session(), allDay);
  // 23:59 那一分钟不在窗口里，两种都算对
  assert.match(out, /(该睡啦|元气满满|今天也加油|来吧，开工)$/);
  const wrapped = { off: ['lunch', 'dinner', 'firstOfDay'], night: ['12:00', '11:59'] };
  assert.match(run(session({ cost: { total_duration_ms: 100 * 60000 } }), wrapped), /(再熬明天起不来|元气满满|今天也加油|来吧，开工)$/);
});

test('a broken or empty config falls back to defaults', () => {
  for (const config of ['{not json', '[]', { lines: { quota5h: [] }, lunch: ['25:00', 'x'], off: 'nope' }]) {
    const out = run(session({ rate_limits: { five_hour: { used_percentage: 95 } } }), config);
    assert.match(out, /^小鹭 \S+ 力竭了$/);
  }
});

test('garbage on stdin still prints a line', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'xiaolu-home-'));
  const res = spawnSync(process.execPath, [SCRIPT], { input: 'not json', env: { ...process.env, HOME: home, TMPDIR: home }, encoding: 'utf8' });
  assert.equal(res.status, 0, res.stderr);
  assert.match(res.stdout, /小鹭/);
});
