#!/usr/bin/env node
// 浏览器协同查询命令行：任何能跑 shell 的 agent 都可用（不依赖某个平台的浏览器插件）。
// 打开一个可见的本机 Chrome（独立 profile，登录态保存在本机），之后每条命令连上它操作一次就退出，
// 浏览器一直开着：登录、扫码、滑块由用户在窗口里完成，填写、点击、读取由 agent 用本命令完成。
// 不识别、不操作任何验证码；不并发。规则见 ../references/browser-assisted-lookup.md。
//
// 用法（从仓库根目录）：
//   node shared/research-gate/scripts/browser_assist.mjs start [网址]
//   ... open <网址> [--wait 秒]    当前标签页打开网址；带 --wait 时遇到登录或验证就等用户完成
//   ... look [--find 文字]         页面状态 + 可操作元素清单（带编号；--find 只列含该文字的）
//   ... fill <编号> <文字>         填写输入框
//   ... select <编号> <选项文字>   选下拉框
//   ... click <编号> [--wait 秒]   点击；带 --wait 时遇到登录或验证就等用户完成再返回
//   ... clicktext <文字> [--wait 秒]  按可见文字点击（清单里没有的脚本按钮，如「搜索」）
//   ... text [--from 文字] [--max 字数]  读页面文本（--from：从该文字第一次出现处读起）
//   ... wait [--timeout 秒]        等用户完成登录或验证，完成即返回（默认 110 秒，不必让用户回复）
//   ... wait --change [--timeout 秒]  等用户亲手操作后页面变化（站点不响应程序点击时）
//   ... save <文件> [--query 条件] [--from 文字]  页面文本落盘，文件头写网址、时间、条件
//   ... shot <png 文件>            截图当前可见区域（看状态用，不从截图转写数据）
//   ... press <编号> <键>          在输入框里按键（如 Enter）
//   ... tabs | tab <序号>          列出 / 切换标签页
//   ... notes [域名]               读本机站点笔记（默认当前页面的域名；all 列出全部）
//   ... note <文字>                给当前页面的域名记一条经验（自动带日期；不记账号、查询对象和结果）
//   ... stop                       关闭浏览器（登录态保留在 profile）
// 环境变量：BROWSER_ASSIST_PROFILE（profile 目录）、BROWSER_ASSIST_PORT（默认 9333）、CHROME_PATH。

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const PORT = Number(process.env.BROWSER_ASSIST_PORT || 9333);
const PROFILE = process.env.BROWSER_ASSIST_PROFILE || path.join(os.homedir(), '.cache', 'ai-for-china-legal', 'browser-assist-profile');
const STATE = path.join(path.dirname(PROFILE), 'browser-assist-state.json');
// 本机站点笔记：每行「日期\t域名\t经验」，不进仓库；站点改版后由使用者现场补记
const NOTES = path.join(path.dirname(PROFILE), 'site-notes.tsv');
const hostOf = (u) => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } };
const CDP = `http://127.0.0.1:${PORT}`;

// 需要用户接手的页面信号（登录墙、验证码、滑块）
const GATE = /扫码登录|支付宝扫码|账号密码登录|请登录|验证码|滑块|拖动.{0,6}(滑块|拼图|验证)|安全验证|人机验证|点选|向右滑动|请完成验证|看不清.{0,4}换一张|依次点击|刷新验证|拖动.{0,10}拼图/;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// 没给网址时窗口里显示的说明页：空白窗口容易被当成多余窗口关掉
const WELCOME = 'data:text/html;charset=utf-8,' + encodeURIComponent(
  '<title>AI 协同查询窗口（请勿关闭）</title><body style="font:18px/1.8 -apple-system,sans-serif;padding:3em;color:#333">' +
  '<h2>AI 协同查询窗口</h2><p>这是 AI 代您查询官方网站用的浏览器窗口，<b>请不要关闭</b>。</p>' +
  '<p>需要您登录、扫码或完成验证时，AI 会在对话里告诉您在哪个页面操作；完成后不用回复，AI 会自动继续。</p>' +
  '<p>查询结束后 AI 会关闭这个窗口，登录状态保留在本机。</p></body>');
const out = (s) => process.stdout.write(s.endsWith('\n') ? s : s + '\n');
// 输出被 head 一类命令提前截断时（EPIPE）不报错，操作本身已完成
process.stdout.on('error', (e) => { if (e.code === 'EPIPE') process.exit(0); throw e; });
const fail = (s) => { process.stderr.write(s + '\n'); process.exit(1); };

function readState() {
  try { return JSON.parse(fs.readFileSync(STATE, 'utf8')); } catch { return {}; }
}

// 标签页在浏览器里的唯一编号：每次连接时页面顺序可能不同，按它认「当前标签页」
async function targetId(ctx, page) {
  const s = await ctx.newCDPSession(page);
  const { targetInfo } = await s.send('Target.getTargetInfo');
  await s.detach().catch(() => {});
  return targetInfo.targetId;
}
function writeState(s) {
  fs.mkdirSync(path.dirname(STATE), { recursive: true });
  fs.writeFileSync(STATE, JSON.stringify(s));
}

function chromePath() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const c = {
    darwin: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge'],
    win32: [
      path.join(process.env['PROGRAMFILES'] || 'C:\\Program Files', 'Google\\Chrome\\Application\\chrome.exe'),
      path.join(process.env['PROGRAMFILES(X86)'] || 'C:\\Program Files (x86)', 'Google\\Chrome\\Application\\chrome.exe'),
      path.join(process.env['LOCALAPPDATA'] || '', 'Google\\Chrome\\Application\\chrome.exe'),
      path.join(process.env['PROGRAMFILES(X86)'] || 'C:\\Program Files (x86)', 'Microsoft\\Edge\\Application\\msedge.exe'),
    ],
    linux: ['/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/microsoft-edge'],
  }[process.platform] || [];
  return c.find((p) => p && fs.existsSync(p));
}

async function alive() {
  try { return (await fetch(`${CDP}/json/version`)).ok; } catch { return false; }
}

async function connect() {
  if (!(await alive())) fail('浏览器没有开着。先运行：start [网址]');
  let chromium;
  try { ({ chromium } = require('playwright-core')); } catch { fail('缺少依赖 playwright-core：在仓库根目录执行 npm install'); }
  const browser = await chromium.connectOverCDP(CDP);
  const ctx = browser.contexts()[0];
  let pages = ctx.pages().filter((p) => !p.url().startsWith('devtools://'));
  if (!pages.length) pages = [await ctx.newPage()];
  // 按唯一编号排序，tabs 列出的序号在各次连接之间保持一致
  const ids = await Promise.all(pages.map((p) => targetId(ctx, p)));
  const order = ids.map((id, i) => [id, pages[i]]).sort((a, b) => (a[0] < b[0] ? -1 : 1));
  pages = order.map((x) => x[1]);
  const sortedIds = order.map((x) => x[0]);
  const st = readState();
  const found = sortedIds.indexOf(st.target);
  const idx = found >= 0 ? found : pages.length - 1;
  const page = pages[idx];
  page.setDefaultTimeout(20000);
  return { browser, ctx, pages, page, idx, ids: sortedIds };
}

async function status(page) {
  const title = await page.title().catch(() => '');
  // 主页面和各 iframe 的文字都看（登录框常在 iframe 里）；标题是登录 / 注册页也算
  let text = '';
  for (const f of page.frames()) text += '\n' + await f.evaluate(() => document.body ? document.body.innerText : '').catch(() => '');
  // 可见的密码框也算登录墙（统一认证页标题里常没有「登录」；网址带 login 不作依据，登录后的回调地址也可能带着）
  const pwd = await page.evaluate(() => [...document.querySelectorAll('input[type=password]')]
    .some((e) => e.getBoundingClientRect().width > 0)).catch(() => false);
  const gate = text.match(GATE) || (/登录|注册/.test(title) ? [`标题：${title}`] : null) ||
    (pwd ? ['密码输入框'] : null);
  return { url: page.url(), title, gate: gate ? gate[0] : '' };
}

// 打开页面后等它真正加载完：有的站先走一道加载校验（标题为 Loading… / Environment Checking），校验完才渲染出可用页面
async function settle(page) {
  await page.waitForLoadState('load', { timeout: 30000 }).catch(() => {});
  for (let i = 0; i < 30 && /^(Loading|Environment Checking|Just a moment|请稍候)/i.test(await page.title().catch(() => '')); i++) await sleep(1000);
  await page.waitForLoadState('load', { timeout: 15000 }).catch(() => {});
  await sleep(1500);
}

// 等用户在窗口里完成登录或验证：页面信号消失即返回（用户不必回复）
async function waitUser(page, secs) {
  const end = Date.now() + secs * 1000;
  let s = await status(page);
  if (!s.gate) return '页面不需要登录或验证。\n' + statusLine(s);
  // 信号消失但页面空白（跳转中、被清空）不算完成，等到有内容的页面
  const blank = async () => page.url() === 'about:blank' ||
    !(await page.evaluate(() => (document.body ? document.body.innerText.trim().length : 0)).catch(() => 0));
  while ((s.gate || await blank()) && Date.now() < end) { await sleep(2000); s = await status(page); }
  if (!s.gate) await sleep(1500); // 验证通过后页面还要加载结果
  if (!s.gate && await blank()) return `页面空白（已等 ${secs} 秒），登录或验证可能未完成：用 tabs 看看，或重新 open 入口。\n` + statusLine(s);
  return s.gate ? `仍需用户接手（已等 ${secs} 秒）。再运行 wait 继续等，或问用户是否放弃本项。\n` + statusLine(s)
    : '用户已完成登录或验证，可以继续。\n' + statusLine(await status(page));
}

function statusLine(s) {
  return `网址：${s.url.startsWith('data:') ? '（说明页）' : s.url}\n标题：${s.title}\n` +
    (s.gate ? `需要用户接手：页面出现「${s.gate}」。请用户在浏览器窗口里完成登录或验证，完成后再继续（不要自己操作验证码）。` : '需要用户接手：否');
}

// 给可操作元素编号（写入 data-ba 属性），输出清单
async function look(page, find = '') {
  const items = await page.evaluate((find) => {
    const vis = (el) => {
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
    };
    const labelOf = (el) => {
      const id = el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      const t = (id && id.innerText) || el.getAttribute('aria-label') || el.getAttribute('placeholder') ||
        el.getAttribute('title') || el.getAttribute('name') || el.innerText || el.value || '';
      return t.replace(/\s+/g, ' ').trim();
    };
    // 表单控件在前、链接在后，全部编号；不带 --find 时链接只列前 60 个（列表页常有大量滚动链接）
    const controls = [...document.querySelectorAll('input:not([type=hidden]), textarea, select, button, [role=button], .btn')];
    const isControl = new Set(controls);
    const links = [...document.querySelectorAll('a[href], [onclick]')].filter((el) => !isControl.has(el));
    document.querySelectorAll('[data-ba]').forEach((e) => e.removeAttribute('data-ba'));
    const res = [];
    let n = 0;
    let linkCount = 0;
    let skipped = 0;
    for (const el of [...controls, ...links]) {
      if (!vis(el)) continue;
      n += 1;
      el.setAttribute('data-ba', String(n));
      const label = labelOf(el);
      if (find ? !label.includes(find) : !isControl.has(el) && ++linkCount > 60) { skipped += 1; continue; }
      const tag = el.tagName.toLowerCase();
      const kind = tag === 'input' ? `input:${el.type || 'text'}` : tag;
      let extra = '';
      if (tag === 'select') extra = ' 选项：' + [...el.options].slice(0, 12).map((o) => o.text.trim()).join('/');
      if (tag === 'input' || tag === 'textarea') extra = el.value ? ` 当前值：${el.value.slice(0, 30)}` : '';
      // 表格行里的链接带上同行文字，便于分辨「查看」是哪一行
      const row = !isControl.has(el) && el.closest('tr');
      const ctx = row ? '  ←行：' + row.innerText.replace(/\s+/g, ' ').trim().slice(0, 60) : '';
      res.push(`[${n}] ${kind} ${label.slice(0, 60)}${extra}${ctx}`);
    }
    if (skipped) res.push(find ? `（其余 ${skipped} 个元素不含「${find}」）` : `（另有 ${skipped} 个链接未列出；用 look --find 文字 查找，读内容用 text）`);
    return res;
  }, find);
  return items.join('\n') || '（没有可见的可操作元素）';
}

async function target(page, ref) {
  const loc = page.locator(`[data-ba="${ref}"]`);
  if (!(await loc.count())) fail(`找不到编号 ${ref}：页面可能已变化，先运行 look 重新编号`);
  return loc.first();
}

async function pageText(page, max, from = '') {
  const t = await page.evaluate(() => document.body ? document.body.innerText : '');
  // 隐去登录账号：页面顶部登录区常显示「欢迎您，账号」或手机号。只取页首 300 字里的账号，
  // 再在全文替换这个确切字符串；正文里的金额、代码等数字不动
  const accounts = new Set();
  const head = t.slice(0, 300);
  for (const m of head.matchAll(/欢迎您[，,]\s*(\S+)/g)) accounts.add(m[1]);
  for (const line of head.split('\n')) {
    const l = line.trim();
    const m = l.match(/(?<!\d)1[3-9]\d{9}(?!\d)/);
    if (m && (l === m[0] || /退出|个人中心|我的|欢迎/.test(l))) accounts.add(m[0]);
    // 站点自己部分打码的账号单独成行（如「135...」「135****1234」）
    else if (/^1\d{2,10}(\.{2,3}|…|\*{2,})\d{0,4}$/.test(l)) accounts.add(l);
  }
  let s = t;
  for (const a of accounts) s = s.split(a).join('〔账号已隐去〕');
  s = s.replace(/\n{3,}/g, '\n\n').trim();
  if (from) {
    const i = s.indexOf(from);
    s = i >= 0 ? s.slice(i) : `（页面里没有「${from}」，以下为全文）\n` + s;
  }
  return s.length > max ? s.slice(0, max) + `\n……（已截断，共 ${s.length} 字；用 --max 调大）` : s;
}

function arg(args, name, dflt) {
  const i = args.indexOf(name);
  if (i < 0) return dflt;
  const v = args[i + 1];
  args.splice(i, 2);
  return v;
}

async function main() {
  const [cmd, ...args] = process.argv.slice(2);
  if (!cmd || cmd === 'help' || cmd === '--help') {
    out(fs.readFileSync(new URL(import.meta.url), 'utf8').split('\n').filter((l) => l.startsWith('//')).map((l) => l.slice(3)).join('\n'));
    return;
  }

  if (cmd === 'start') {
    if (!(await alive())) {
      const exe = chromePath();
      if (!exe) fail('没找到 Chrome / Edge。安装 Google Chrome，或用 CHROME_PATH 指定浏览器程序路径');
      fs.mkdirSync(PROFILE, { recursive: true });
      const child = spawn(exe, [
        `--user-data-dir=${PROFILE}`, `--remote-debugging-port=${PORT}`, '--remote-debugging-address=127.0.0.1',
        '--no-first-run', '--no-default-browser-check', '--lang=zh-CN', args[0] || WELCOME,
      ], { detached: true, stdio: 'ignore' });
      child.unref();
      for (let i = 0; i < 40 && !(await alive()); i++) await sleep(250);
      if (!(await alive())) fail('Chrome 已启动但连不上调试端口；检查端口 ' + PORT + ' 是否被占用');
      writeState({});
      if (args[0]) { const c = await connect(); await settle(c.page); await c.browser.close().catch(() => {}); }
      out(`已打开浏览器窗口（profile：${PROFILE}）。`);
    } else if (args[0]) {
      const { browser, page } = await connect();
      await page.goto(args[0], { waitUntil: 'domcontentloaded', timeout: 45000 });
      await settle(page);
      out(statusLine(await status(page)));
      await browser.close().catch(() => {});
      return;
    } else {
      out('浏览器已经开着。');
    }
    const { browser, page } = await connect();
    out(statusLine(await status(page)));
    await browser.close().catch(() => {});
    return;
  }

  if (cmd === 'stop') {
    if (!(await alive())) { out('浏览器没有开着。'); return; }
    const { chromium } = require('playwright-core');
    const b = await chromium.connectOverCDP(CDP);
    const s = await b.newBrowserCDPSession();
    await s.send('Browser.close').catch(() => {});
    out('已关闭浏览器；登录态保留在 profile。');
    return;
  }

  if (cmd === 'notes' && args[0]) {
    const want = args[0].replace(/^www\./, '');
    const lines = fs.existsSync(NOTES) ? fs.readFileSync(NOTES, 'utf8').split('\n').filter(Boolean) : [];
    const hit = want === 'all' ? lines : lines.filter((l) => { const h = l.split('\t')[1] || ''; return h === want || h.endsWith('.' + want) || want.endsWith('.' + h); });
    out(hit.length ? hit.join('\n') : `本机没有「${want}」的笔记（${NOTES}）。`);
    return;
  }

  const { browser, pages, page, idx, ids } = await connect();
  try {
    switch (cmd) {
      case 'open': {
        const w = Number(arg(args, '--wait', 0));
        if (!args[0]) fail('用法：open <网址> [--wait 秒]');
        await page.goto(args[0], { waitUntil: 'domcontentloaded', timeout: 45000 });
        await settle(page);
        const s = await status(page);
        out(s.gate && w ? await waitUser(page, w) : statusLine(s));
        break;
      }
      case 'look': {
        const find = arg(args, '--find', '');
        out(statusLine(await status(page)));
        out('可操作元素：\n' + (await look(page, find)));
        break;
      }
      case 'fill': {
        const [ref, ...rest] = args;
        const el = await target(page, ref);
        await el.fill(rest.join(' '));
        out(`已填写 [${ref}]`);
        break;
      }
      case 'select': {
        const [ref, ...rest] = args;
        const el = await target(page, ref);
        await el.selectOption({ label: rest.join(' ') });
        out(`已选择 [${ref}] ${rest.join(' ')}`);
        break;
      }
      case 'click':
      case 'clicktext': {
        const w = Number(arg(args, '--wait', 0));
        let el;
        if (cmd === 'click') el = await target(page, args[0]);
        else {
          const text = args.join(' ');
          let loc = page.getByText(text, { exact: true }).filter({ visible: true });
          if (!(await loc.count())) loc = page.getByText(text).filter({ visible: true }); // 文字和数字在同一元素里时
          const n = await loc.count();
          if (!n) fail(`页面上没有可见的「${text}」`);
          el = loc.first();
          if (n > 1) out(`有 ${n} 处「${text}」，点了第一处。`);
        }
        const before = new Set(page.context().pages());
        await el.click();
        // 验证弹层常在请求返回后才出现：最多再看 6 秒
        for (let i = 0; i < 8; i++) {
          await sleep(i ? 500 : 2000);
          if ((await status(page)).gate) break;
        }
        const now = page.context().pages();
        const fresh = now.find((p) => !before.has(p));
        if (fresh) {
          writeState({ target: await targetId(page.context(), fresh) });
          await fresh.waitForLoadState('domcontentloaded').catch(() => {});
          await sleep(1500);
          out('点击后打开了新标签页，已切换过去。');
          const s = await status(fresh);
          out(s.gate && w ? await waitUser(fresh, w) : statusLine(s));
        } else {
          const s = await status(page);
          out(s.gate && w ? await waitUser(page, w) : statusLine(s));
        }
        break;
      }
      case 'text': {
        const max = Number(arg(args, '--max', 6000));
        const from = arg(args, '--from', '');
        out(statusLine(await status(page)));
        out('——页面文本——\n' + (await pageText(page, max, from)));
        break;
      }
      case 'wait': {
        const secs = Number(arg(args, '--timeout', 110));
        if (args.includes('--change')) {
          // 用户亲手操作（站点不响应程序点击时）：等任一标签页的网址或当前页文字变化
          const sig = async () => (await page.context().pages().map((p) => p.url()).join('|')) +
            (await page.evaluate(() => document.body ? document.body.innerText.length : 0).catch(() => 0));
          const start = await sig();
          const end = Date.now() + secs * 1000;
          while ((await sig()) === start && Date.now() < end) await sleep(2000);
          const changed = (await sig()) !== start;
          if (changed) await sleep(2500);
          out(changed ? '页面有变化（用户已操作），可以继续；用 tabs 看是否打开了新标签页。' : `已等 ${secs} 秒，页面没有变化。`);
          break;
        }
        out(await waitUser(page, secs));
        break;
      }
      case 'save': {
        const query = arg(args, '--query', '');
        const from = arg(args, '--from', '');
        const file = args[0];
        if (!file) fail('用法：save <文件> [--query 查询条件] [--from 文字]');
        const body = await pageText(page, 1e7, from);
        const head = `来源网址：${page.url()}\n页面标题：${await page.title()}\n查询时间：${new Date().toLocaleString('zh-CN', { hour12: false })}\n查询条件：${query || '（未填）'}\n取得方式：浏览器协同查询，页面文本\n\n`;
        fs.mkdirSync(path.dirname(path.resolve(file)), { recursive: true });
        fs.writeFileSync(file, head + body + '\n');
        out(`已保存 ${file}（${body.length} 字）`);
        break;
      }
      case 'press': {
        const w = Number(arg(args, '--wait', 0));
        const [ref, key] = args;
        if (!key) fail('用法：press <编号> <键>（如 Enter）');
        await (await target(page, ref)).press(key);
        await sleep(2500);
        const s = await status(page);
        out(s.gate && w ? await waitUser(page, w) : statusLine(s));
        break;
      }
      case 'notes': {
        const h = hostOf(page.url());
        const lines = fs.existsSync(NOTES) ? fs.readFileSync(NOTES, 'utf8').split('\n').filter(Boolean) : [];
        const hit = lines.filter((l) => (l.split('\t')[1] || '') === h);
        out(hit.length ? hit.join('\n') : `本机没有「${h}」的笔记（${NOTES}）。`);
        break;
      }
      case 'note': {
        const text = args.join(' ').replace(/[\t\n]+/g, ' ').trim();
        if (!text) fail('用法：note <经验>');
        const h = hostOf(page.url());
        if (!h) fail('当前页面没有域名，先打开要记的网站');
        fs.mkdirSync(path.dirname(NOTES), { recursive: true });
        fs.appendFileSync(NOTES, `${new Date().toISOString().slice(0, 10)}\t${h}\t${text}\n`);
        out(`已记入本机站点笔记：${h}`);
        break;
      }
      case 'shot': {
        const file = args[0];
        if (!file) fail('用法：shot <png 文件>');
        fs.mkdirSync(path.dirname(path.resolve(file)), { recursive: true });
        await page.screenshot({ path: file });
        out(`已截图 ${file}（只用于看页面状态；案号、日期、金额以 text 读出的文字为准）`);
        break;
      }
      case 'tabs': {
        out(pages.map((p, i) => `${i === idx ? '*' : ' '}${i} ${p.url()}`).join('\n'));
        break;
      }
      case 'tab': {
        const n = Number(args[0]);
        if (!(n >= 0 && n < pages.length)) fail(`没有标签页 ${args[0]}；用 tabs 查看`);
        writeState({ target: ids[n] });
        await pages[n].bringToFront();
        out(statusLine(await status(pages[n])));
        break;
      }
      default:
        fail(`不认识的命令：${cmd}（help 查看用法）`);
    }
  } finally {
    // 只断开连接，不关闭浏览器
    await browser.close().catch(() => {});
  }
}

main().catch((e) => fail('出错：' + e.message.split('\n')[0]));
