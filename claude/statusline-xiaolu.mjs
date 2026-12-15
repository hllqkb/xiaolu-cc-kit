// 小鹭：白鹭主题的状态栏看板娘（2026-12-11）。
// 读 Claude Code 交给状态栏的 stdin，按上下文占用、5 小时额度和时间换表情，
// 再把同一份 stdin 原样交给 claude-hud，小鹭接在 HUD 第一行末尾。
// 只用全角字符和 ASCII：歧义宽度字符在霞鹜文楷等宽里会叠字。
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const HUD = path.join(os.homedir(), '.claude/plugins/claude-hud/statusline.mjs');

// 默认台词和时间点。想改就建 ~/.claude/xiaolu.config.json（或用 XIAOLU_CONFIG 指定路径），只写要改的键，
// 样例见仓库的 claude/xiaolu.config.example.json。配置读不了或写错了就用默认值。
const DEFAULTS = {
  name: '小鹭',
  workStart: '10:30', // 这个点之后当天第一个会话说开工
  lunch: ['12:00', '13:30'],
  dinner: ['18:30', '19:30'],
  night: ['01:00', '06:00'],
  off: [], // 不想要的状态，写 lines 里的键名，比如 ["dirtyMain", "lunch"]
  lines: {
    quota5h: ['力竭了'],
    contextFull: ['脑子快装满了'],
    error: ['绷不住了，报错了'],
    night: ['该睡啦'],
    nightLong: ['再熬明天起不来'],
    quotaWeek: ['这周额度快用完了'],
    dirtyMain: ['主检出有改动，该开 worktree 了'],
    tool: ['在跑 {tool}'],
    contextHalf: ['有点撑了'],
    firstOfDay: ['开工，可以可以'],
    lunch: ['该吃午饭了'],
    dinner: ['晚饭吃了没'],
    idle: ['等你回来', '不急，我在这', '歇够了就接着干'],
    working: ['认真干活中', '稳稳推进'],
    fresh: ['元气满满', '今天也加油', '来吧，开工'],
  },
};
let user = {};
try {
  const file = process.env.XIAOLU_CONFIG || path.join(os.homedir(), '.claude/xiaolu.config.json');
  const parsed = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) user = parsed;
} catch {}
const cfg = { ...DEFAULTS, ...user, lines: { ...DEFAULTS.lines, ...(user.lines && typeof user.lines === 'object' ? user.lines : {}) } };
const off = new Set(Array.isArray(cfg.off) ? cfg.off : []);
const on = (key) => !off.has(key);
const NAME = typeof cfg.name === 'string' && cfg.name.trim() ? cfg.name.trim() : DEFAULTS.name;
// "10:30" -> 当天第几分钟；写错了用默认值
const toMin = (v, fallback) => {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(v ?? ''));
  return m && Number(m[1]) < 24 && Number(m[2]) < 60 ? Number(m[1]) * 60 + Number(m[2]) : toMin(fallback);
};
const span = (key) => {
  const v = Array.isArray(cfg[key]) && cfg[key].length === 2 ? cfg[key] : DEFAULTS[key];
  return [toMin(v[0], DEFAULTS[key][0]), toMin(v[1], DEFAULTS[key][1])];
};

const input = fs.readFileSync(0, 'utf8');
let data = {};
try {
  data = JSON.parse(input);
} catch {
  data = {};
}

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const ctx = num(data?.context_window?.used_percentage) ?? 0;
const fiveHour = num(data?.rate_limits?.five_hour?.used_percentage) ?? 0;
const sevenDay = num(data?.rate_limits?.seven_day?.used_percentage) ?? 0;
const durMin = (num(data?.cost?.total_duration_ms) ?? 0) / 60000;
const now = new Date();
const hour = now.getHours();
const minute = now.getMinutes();
const nowMin = hour * 60 + minute;
// 时间段可以跨零点，比如 ["23:00", "06:00"]
const within = (key) => {
  const [from, to] = span(key);
  return from <= to ? nowMin >= from && nowMin < to : nowMin >= from || nowMin < to;
};

// 同一分钟内表情和台词稳定，不同会话错开
const seed = [...String(data?.session_id ?? '')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
const pick = (xs) => xs[(minute + seed) % xs.length];

// 读 transcript 末尾，判断「正在跑工具」或「刚报错」；任何异常都当没有
function recentActivity() {
  try {
    const file = data?.transcript_path;
    if (!file) return {};
    const fd = fs.openSync(file, 'r');
    const size = fs.fstatSync(fd).size;
    const len = Math.min(size, 128 * 1024);
    const buf = Buffer.alloc(len);
    fs.readSync(fd, buf, 0, len, size - len);
    fs.closeSync(fd);
    const rows = buf.toString('utf8').split('\n').slice(size > len ? 1 : 0).filter(Boolean);
    const open = new Map(); // tool_use id -> name
    let lastResultError = false;
    let lastKind = '';
    for (const row of rows.slice(-60)) {
      let e;
      try { e = JSON.parse(row); } catch { continue; }
      const content = e?.message?.content;
      if (!Array.isArray(content)) continue;
      for (const c of content) {
        if (c?.type === 'tool_use') { open.set(c.id, c.name); lastKind = 'use'; }
        if (c?.type === 'tool_result') {
          open.delete(c.tool_use_id);
          lastResultError = c.is_error === true;
          lastKind = 'result';
        }
      }
    }
    const names = [...open.values()];
    return { running: names.length ? names[names.length - 1] : null, errored: lastKind === 'result' && lastResultError };
  } catch {
    return {};
  }
}
const act = recentActivity();

// git 状态：分支名和未提交文件数；缓存 20 秒，失败就当没有
function gitState() {
  try {
    const cwd = data?.workspace?.current_dir ?? data?.cwd;
    if (!cwd) return {};
    const cache = path.join(os.tmpdir(), `xiaolu-git-${seed}.json`);
    try {
      const c = JSON.parse(fs.readFileSync(cache, 'utf8'));
      if (c.cwd === cwd && Date.now() - c.at < 20000) return c;
    } catch {}
    const run = (args) => spawnSync('git', ['-C', cwd, ...args], { encoding: 'utf8', timeout: 800 });
    const b = run(['symbolic-ref', '--short', '-q', 'HEAD']); // 无提交的新仓库和 detached 都不会误判
    if (b.status !== 0 && b.status !== 1) return {};
    const st = run(['status', '--porcelain']);
    const dirty = (st.stdout ?? '').split('\n').filter(Boolean).length;
    const out = { cwd, at: Date.now(), branch: b.stdout.trim(), dirty };
    try { fs.writeFileSync(cache, JSON.stringify(out)); } catch {}
    return out;
  } catch {
    return {};
  }
}
const git = gitState();
const onMain = git.branch === 'main' || git.branch === 'master';

// 离开多久了：transcript 最近一次写入距今
let idleMin = 0;
try { idleMin = (Date.now() - fs.statSync(data.transcript_path).mtimeMs) / 60000; } catch {}

// 台词每 5 分钟换一句，免得总是同一句
const say = (xs) => xs[(Math.floor(Date.now() / 300000) + seed) % xs.length];
// workStart（默认 10:30）之后当天第一个会话，前 10 分钟说一句开工；标记存在临时目录，按天一个
let firstOfDay = false;
try {
  if (nowMin >= toMin(cfg.workStart, DEFAULTS.workStart)) {
    const day = `${now.getFullYear()}${now.getMonth() + 1}${now.getDate()}`;
    const mark = path.join(os.tmpdir(), `xiaolu-first-${day}.json`);
    const sid = String(data?.session_id ?? seed);
    let m = null;
    try { m = JSON.parse(fs.readFileSync(mark, 'utf8')); } catch {}
    if (!m) {
      m = { sid, at: Date.now() };
      fs.writeFileSync(mark, JSON.stringify(m));
    }
    firstOfDay = m.sid === sid && Date.now() - m.at < 600000;
  }
} catch {}
const toolName = act.running && /^[A-Za-z0-9_]{1,12}$/.test(act.running) ? act.running : null;

// 取某个状态的台词：配置里可以写一句或一组，空的、写错的用默认值；一组的每 5 分钟换一句
const lineOf = (key) => {
  let xs = cfg.lines[key];
  if (typeof xs === 'string') xs = [xs];
  if (!Array.isArray(xs)) xs = DEFAULTS.lines[key];
  xs = xs.filter((x) => typeof x === 'string' && x.trim());
  if (!xs.length) xs = DEFAULTS.lines[key];
  return say(xs).replace(/[\x00-\x1f\x7f]/g, '').replace('{tool}', toolName ?? '');
};

// 从上到下第一个命中的算数
let face;
let key;
if (on('quota5h') && fiveHour >= 90) {
  face = pick(['(Ｔ＿Ｔ)', '(；＿；)']);
  key = 'quota5h';
} else if (on('contextFull') && ctx >= 80) {
  face = pick(['(＞＿＜)', '(＠＿＠)']);
  key = 'contextFull';
} else if (on('error') && act.errored) {
  face = pick(['(；・ｖ・)', '(・＿・；)']);
  key = 'error';
} else if (on('night') && within('night')) {
  face = '(－＿－)zzZ';
  key = durMin >= 90 && on('nightLong') ? 'nightLong' : 'night';
} else if (on('quotaWeek') && sevenDay >= 85) {
  face = pick(['(・＿・；)', '(；＿；)']);
  key = 'quotaWeek';
} else if (on('dirtyMain') && onMain && git.dirty > 0) {
  face = pick(['(・＿・；)', '(；・ｖ・)']);
  key = 'dirtyMain';
} else if (on('tool') && toolName) {
  face = pick(['(・ｏ・)ｂ', '(＾ｏ＾)／']);
  key = 'tool';
} else if (on('contextHalf') && ctx >= 50) {
  face = pick(['(・＿・；)', '(；・ｖ・)']);
  key = 'contextHalf';
} else if (on('firstOfDay') && firstOfDay) {
  face = '(＾ｏ＾)／';
  key = 'firstOfDay';
} else if (on('lunch') && within('lunch')) {
  face = '(・ｖ・)';
  key = 'lunch';
} else if (on('dinner') && within('dinner')) {
  face = '(・ｖ・)';
  key = 'dinner';
} else if (on('idle') && idleMin >= 30) {
  face = pick(['(－ｖ－)', '(－＿－)']);
  key = 'idle';
} else if (ctx >= 20) {
  face = pick(['(・ｖ・)', '(・ｏ・)ｂ']);
  key = 'working';
} else {
  face = pick(['(＾ｖ＾)', '(＾ｏ＾)／']);
  key = 'fresh';
}
const line = lineOf(key);

const rgb = (r, g, b, s) => `\x1b[38;2;${r};${g};${b}m${s}\x1b[0m`;
const xiaolu = `${rgb(170, 83, 59, NAME)} ${rgb(52, 53, 46, face)} ${rgb(107, 107, 97, line)}`;

// 显示宽度：全角和汉字算 2 列，其余算 1 列
const width = (s) => [...s].reduce((a, c) => a + (c.charCodeAt(0) > 0x2e7f ? 2 : 1), 0);
const reserved = width(`${NAME} ${face} ${line}`) + 2;

const env = { ...process.env };
const columns = Number.parseInt(env.COLUMNS ?? '', 10);
if (columns > 0) env.COLUMNS = String(Math.max(20, columns - reserved));

const hud = spawnSync(process.execPath, [HUD], { input, env, encoding: 'utf8', timeout: 5000 });
const lines = (hud.stdout ?? '').replace(/\n+$/, '').split('\n');

if (lines.length === 1 && lines[0] === '') {
  process.stdout.write(`${xiaolu}\n`);
} else {
  lines[0] = `${lines[0]}  ${xiaolu}`;
  process.stdout.write(`${lines.join('\n')}\n`);
}
