'use strict';
// 局域网服务：静态页面 + SSE 推送局面 + POST 接收操作。无第三方依赖。
const http = require('http');
const fs = require('fs');
const os = require('os');
const dgram = require('dgram');
const path = require('path');
const { randomUUID, createHmac, timingSafeEqual } = require('crypto');
const { Game, MAX_SEATS } = require('./game');
const { createBrain, decide, afterHand, NAMES } = require('./bot');

const PORT = Number(process.env.PORT || process.argv[2]) || 3000;
const PASSWORD = (process.env.PASSWORD || '').trim(); // 房间密码，留空表示不需要
const PUBLIC_URL = process.env.RENDER_EXTERNAL_URL; // 由 Render 自动提供
if (process.env.RENDER && PASSWORD.length < 6) {
  console.error('公网部署必须设置至少 6 位的房间密码：请在 Render 的 Environment 页面填写 PASSWORD');
  process.exit(1);
}
const OFFLINE_SECONDS = 10; // 掉线玩家最多让大家等多久
const DELAY = { street: 900, runout: 2000, fold: 4000, showdown: 8000, start: 1200 };

// 密码验证通过后发给浏览器的凭证。由密码算出，服务重启后仍有效，改密码后失效。
const passFor = (password) => createHmac('sha256', password).update('holdem-pass').digest('hex');
const PASS = passFor(PASSWORD);
const same = (a, b) => a.length === b.length && timingSafeEqual(Buffer.from(a), Buffer.from(b));
const unlocked = (pass) => !PASSWORD || (typeof pass === 'string' && /^[0-9a-f]{64}$/.test(pass) && same(pass, PASS));

// 全服每分钟最多允许 20 次密码错误，防止暴力猜测；已进入的玩家不受影响
let wrong = { since: 0, count: 0 };
function login(password) {
  const now = Date.now();
  if (now - wrong.since > 60000) wrong = { since: now, count: 0 };
  if (wrong.count >= 20) throw new Error('密码错误次数过多，请一分钟后再试');
  if (!same(passFor(String(password || '').trim()), PASS)) { wrong.count++; throw new Error('房间密码不对'); }
  return { pass: PASS };
}

const logs = [];
let logId = 0;
function addLog(text, from) {
  logs.push({ id: ++logId, text, from });
  if (logs.length > 80) logs.shift();
}

const game = new Game({ log: addLog });
const tokens = new Map(); // token -> 玩家 id
const clients = new Set(); // { res, token, lastLog }
let running = false;
let timer = { seq: -1, deadline: 0, total: 0 };

const playerOf = (token) => {
  const p = game.get(tokens.get(token));
  return p && !p.leaving ? p : null;
};
// 房主：最早加入且在线的真人玩家，掉线时自动顺延
const host = () => game.players.find((p) => !p.bot && p.connected && !p.leaving);

const urls = [];
function findUrls(done) {
  if (PUBLIC_URL) { urls.push(PUBLIC_URL); return done(); }
  try {
    for (const i of Object.values(os.networkInterfaces()).flat()) {
      if (i.family === 'IPv4' && !i.internal) urls.push(`http://${i.address}:${PORT}`);
    }
  } catch { /* 较新的安卓系统禁止读取网卡列表，改用下面的办法 */ }
  if (urls.length) return done();
  // UDP 的 connect 只选择出口网卡，不会真的发出数据
  const sock = dgram.createSocket('udp4');
  const end = () => { sock.close(); done(); };
  sock.once('error', end);
  sock.connect(9, '192.168.255.254', () => {
    const { address } = sock.address();
    if (address && address !== '0.0.0.0' && !address.startsWith('127.')) urls.push(`http://${address}:${PORT}`);
    end();
  });
}

// ---- 电脑玩家 ----
const brains = new Map(); // 玩家 id -> 性格与状态
let botMove = { seq: -1, at: 0 };

function addBot() {
  const used = new Set(game.players.map((p) => p.name));
  const names = NAMES.filter((n) => !used.has(n));
  const p = game.join(names[Math.floor(Math.random() * names.length)] || `电脑${game.players.length + 1}`, true);
  brains.set(p.id, createBrain());
}

// 满座时请一名电脑给真人让位；牌局进行中则等它打完这一局
function freeSeat() {
  if (game.players.length < MAX_SEATS) return;
  const yielding = game.players.some((p) => p.leaving);
  const bot = game.players.find((p) => p.bot && !p.leaving);
  if (!bot && !yielding) return;
  if (game.phase === 'idle') return game.leave(bot.id);
  if (!yielding) { bot.leaving = true; addLog(`${bot.name} 打完本局后让座`); }
  throw new Error('座位已满，已请一名电脑让座，请在本局结束后再点入座');
}

// 思考时间随机，与牌力无关；真人都弃牌后加快节奏
function thinkTime() {
  const human = game.live().some((p) => !p.bot);
  if (!human) return 400 + Math.random() * 400;
  const p = game.get(game.turn);
  const big = game.legal(p.id).toCall > (p.chips + p.bet) * 0.25;
  return 900 + Math.random() * 1400 + (big ? 600 + Math.random() * 1500 : 0);
}

function botAct(p) {
  try {
    const d = decide(game.botView(p.id), brains.get(p.id));
    game.act(p.id, d.action, d.amount);
  } catch (e) {
    console.error('电脑决策出错：', e);
    game.act(p.id, game.legal(p.id).canCheck ? 'check' : 'fold');
  }
}

function settleBots() {
  for (const p of game.players) {
    if (!p.bot || !p.inHand) continue;
    const won = game.result.winners.some((w) => w.id === p.id);
    if (afterHand(brains.get(p.id), won ? 0 : p.startChips - p.chips, game.config.bb, won && !game.result.showdown)) game.show(p.id);
  }
}

// 局间：清理已离开的电脑，并给输光的电脑补充筹码
function tidyBots() {
  for (const id of brains.keys()) if (!game.get(id)) brains.delete(id);
  for (const p of game.players) if (p.bot && p.chips === 0) game.rebuy(p.id);
}

// 局面推进到新节点时重设倒计时
function syncTimer() {
  if (timer.seq === game.seq) return;
  if (game.wait === 'hand') settleBots();
  let ms = 0;
  if (game.turn) ms = game.config.seconds * 1000;
  else if (game.wait === 'street') ms = game.runout ? DELAY.runout : DELAY.street;
  else if (game.wait === 'hand') ms = game.result.showdown ? DELAY.showdown : DELAY.fold;
  timer = { seq: game.seq, total: ms, deadline: Date.now() + ms };
}

function broadcast() {
  syncTimer();
  const h = host();
  for (const c of clients) {
    const p = playerOf(c.token);
    const state = {
      ...game.view(p ? p.id : null), running, urls,
      seq: game.seq,
      logs: logs.filter((l) => l.id > c.lastLog), // 只发新增的记录
      host: h ? h.id : null,
      left: Math.max(0, timer.deadline - Date.now()), total: timer.total,
    };
    c.lastLog = logId;
    c.res.write(`data: ${JSON.stringify(state)}\n\n`);
  }
}

let idleSince = 0;
setInterval(() => {
  const now = Date.now();
  if (game.phase === 'idle') {
    if (running) tidyBots();
    if (!running || !host() || game.eligible().length < 2) { idleSince = 0; return; }
    if (!idleSince) { idleSince = now; return; }
    if (now - idleSince < DELAY.start) return;
    idleSince = 0;
    game.startHand();
    return broadcast();
  }
  if (game.turn) {
    const p = game.get(game.turn);
    if (p.bot) {
      if (botMove.seq !== game.seq) botMove = { seq: game.seq, at: now + thinkTime() };
      if (now < botMove.at) return;
      botAct(p);
      return broadcast();
    }
    if (!p.connected) timer.deadline = Math.min(timer.deadline, now + OFFLINE_SECONDS * 1000);
    if (now < timer.deadline) return;
    if (p.connected && ++p.timeouts >= 2) { p.sitOut = true; addLog(`${p.name} 连续超时，自动暂离`); }
    game.act(p.id, game.legal(p.id).canCheck ? 'check' : 'fold');
    return broadcast();
  }
  if (game.wait && now >= timer.deadline) {
    game.advance();
    idleSince = game.phase === 'idle' ? now - DELAY.start : 0; // 局间不再额外等待
    broadcast();
  }
}, 100);

setInterval(() => { for (const c of clients) c.res.write(': ping\n\n'); }, 15000);

function handle(msg) {
  if (msg.type === 'login') return login(msg.password);
  if (!unlocked(msg.pass)) throw new Error('请先输入房间密码');
  if (msg.type === 'join') {
    if (playerOf(msg.token)) return { token: msg.token };
    freeSeat();
    const p = game.join(msg.name);
    p.connected = false; // 建立推送连接后才算在线
    const token = randomUUID();
    tokens.set(token, p.id);
    return { token };
  }
  const me = playerOf(msg.token);
  if (!me) throw new Error('请先入座');
  const needHost = () => { if (host() !== me) throw new Error('只有房主可以操作'); };
  switch (msg.type) {
    case 'act':
      // 带上序号，避免网络延迟时把操作用到下一轮
      if (msg.seq !== game.seq) throw new Error('局面已变化，请重新操作');
      game.act(me.id, msg.action, msg.amount);
      me.timeouts = 0;
      break;
    case 'show': game.show(me.id); break;
    case 'rebuy': game.rebuy(me.id); break;
    case 'sit': me.sitOut = !!msg.out; me.timeouts = 0; addLog(`${me.name} ${me.sitOut ? '暂离（下一局起）' : '回到牌桌'}`); break;
    case 'leave': game.leave(me.id); tokens.delete(msg.token); break;
    case 'chat': {
      const text = String(msg.text || '').trim().slice(0, 100);
      if (text) addLog(text, me.name);
      break;
    }
    case 'run':
      needHost();
      if (msg.on && game.phase === 'idle') tidyBots();
      if (msg.on && game.eligible().length < 2) throw new Error('至少需要 2 名在线且有筹码的玩家');
      running = !!msg.on;
      addLog(running ? '房主开始了牌局' : '房主已暂停，本局结束后停止');
      break;
    case 'addBot': needHost(); addBot(); break;
    case 'config': needHost(); game.setConfig(msg.config || {}); break;
    case 'kick': {
      needHost();
      const target = game.get(msg.id);
      if (target && target !== me) game.leave(target.id);
      break;
    }
    default: throw new Error('未知请求');
  }
  return {};
}

const server = http.createServer((req, res) => {
  let url;
  try { url = new URL(req.url, 'http://localhost'); } catch { return res.writeHead(400).end(); }
  if (req.method === 'GET' && url.pathname === '/') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-cache' });
    return fs.createReadStream(path.join(__dirname, 'index.html')).pipe(res);
  }
  if (req.method === 'GET' && url.pathname === '/health') return res.writeHead(200).end('ok');
  if (req.method === 'GET' && url.pathname === '/events') {
    res.writeHead(200, { 'Content-Type': 'text/event-stream; charset=utf-8', 'Cache-Control': 'no-cache', Connection: 'keep-alive', 'X-Accel-Buffering': 'no' });
    if (!unlocked(url.searchParams.get('pass'))) return res.end('data: {"locked":true}\n\n');
    const client = { res, token: url.searchParams.get('token') || '', lastLog: 0 };
    clients.add(client);
    const p = playerOf(client.token);
    if (p) p.connected = true;
    broadcast();
    return req.on('close', () => {
      clients.delete(client);
      const q = playerOf(client.token);
      if (q && ![...clients].some((c) => c.token === client.token)) { q.connected = false; broadcast(); }
    });
  }
  if (req.method === 'POST' && url.pathname === '/api') {
    let body = '';
    req.setEncoding('utf8');
    req.on('data', (d) => { body += d; if (body.length > 4096) req.destroy(); });
    return req.on('end', () => {
      let out;
      try {
        out = handle(Object(JSON.parse(body)));
      } catch (e) {
        res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
        return res.end(JSON.stringify({ error: e.message }));
      }
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify(out));
      broadcast();
    });
  }
  res.writeHead(404).end();
});

server.on('error', (e) => {
  console.error(e.code === 'EADDRINUSE' ? `端口 ${PORT} 被占用，换一个试试：node server.js 3001` : e.message);
  process.exit(1);
});
server.listen(PORT, '0.0.0.0', () => {
  console.log('德州扑克已启动');
  console.log(`  本机打开：http://localhost:${PORT}`);
  console.log(PASSWORD ? '  已启用房间密码' : '  未设置房间密码，能打开网页的人都可以加入');
  findUrls(() => {
    for (const u of urls) console.log(`  ${PUBLIC_URL ? '' : '同一局域网的'}朋友打开：${u}`);
    if (!urls.length) console.log(`  没能自动找到局域网地址，请在 Wi-Fi 设置里查看本机 IP，朋友打开 http://本机IP:${PORT}`);
  });
});
