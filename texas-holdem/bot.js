'use strict';
// 电脑玩家的决策。只接收 game.botView() 给出的公开信息和自己的底牌，看不到别人的牌。
// 思路：用胜率与底池赔率做近似最优的价值判断，再按性格混入诈唬、慢打和抓诈，使打法难以预测。
const { evaluate, MAX_SEATS } = require('./game');

const RANKS = '23456789TJQKA';
const DECK = [...RANKS].flatMap((r) => [...'shdc'].map((s) => r + s));
const rank = (c) => RANKS.indexOf(c[0]) + 2;
const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));

// loose 入池宽松度，aggr 进攻性，bluff 诈唬频率，sticky 跟注黏度，trap 慢打概率
const STYLES = [
  { id: '稳健', loose: 0.85, aggr: 0.65, bluff: 0.8, sticky: 0, trap: 0.15 },
  { id: '激进', loose: 1.35, aggr: 0.9, bluff: 1.6, sticky: 0.01, trap: 0.08 },
  { id: '黏人', loose: 1.4, aggr: 0.35, bluff: 0.45, sticky: 0.07, trap: 0.2 },
  { id: '狡猾', loose: 1.05, aggr: 0.7, bluff: 1.25, sticky: 0.02, trap: 0.4 },
];
const NAMES = ['阿尔法', '老千层', '河牌侠', '慢半拍', '铁公鸡', '大忽悠', '笑面虎', '算盘哥', '冷面', '跟到底', '小狐狸', '赌城客'];

function createBrain(rnd = Math.random) {
  const style = STYLES[Math.floor(rnd() * STYLES.length)];
  const vary = (v) => v * (0.85 + rnd() * 0.3); // 同一性格之间也略有差别
  return {
    style: style.id, loose: vary(style.loose), aggr: vary(style.aggr), bluff: vary(style.bluff), sticky: style.sticky, trap: vary(style.trap),
    tilt: 0, // 输掉大底池后短暂上头：打得更松、更爱诈唬
    handNo: -1, bluffing: false,
  };
}

// ---- 起手牌强度：Chen 公式换算成百分位，0 最强，1 最弱 ----
function chen(a, b) {
  const hi = Math.max(rank(a), rank(b)), lo = Math.min(rank(a), rank(b));
  const base = { 14: 10, 13: 8, 12: 7, 11: 6 }[hi] || hi / 2;
  if (hi === lo) return Math.max(5, base * 2);
  const gap = hi - lo - 1;
  let s = base - (gap === 0 ? 0 : gap === 1 ? 1 : gap === 2 ? 2 : gap === 3 ? 4 : 5);
  if (a[1] === b[1]) s += 2;
  if (gap <= 1 && hi < 12) s += 1;
  return s + hi / 100 + lo / 1000; // 小数部分只用来区分同分的牌
}
const handKey = (a, b) => (rank(a) >= rank(b) ? a[0] + b[0] : b[0] + a[0]) + (a[1] === b[1] ? 's' : 'o');
const PERCENTILE = (() => {
  const all = [];
  for (let i = 0; i < 52; i++) for (let j = i + 1; j < 52; j++) all.push([handKey(DECK[i], DECK[j]), chen(DECK[i], DECK[j])]);
  all.sort((x, y) => y[1] - x[1]);
  const map = new Map();
  all.forEach(([k], i) => { if (!map.has(k)) map.set(k, i / all.length); });
  return map;
})();
const percentile = (hole) => PERCENTILE.get(handKey(hole[0], hole[1]));

// 同花听牌或两头顺听牌（须用到自己的底牌）
function hasDraw(hole, board) {
  if (board.length < 3 || board.length > 4) return false;
  const all = [...hole, ...board];
  for (const c of hole) if (all.filter((x) => x[1] === c[1]).length === 4) return true;
  const set = new Set(all.map(rank));
  for (let lo = 2; lo <= 10; lo++) {
    const run = [lo, lo + 1, lo + 2, lo + 3];
    if (run.every((r) => set.has(r)) && hole.some((c) => run.includes(rank(c)))) return true;
  }
  return false;
}

// 底牌是否与公共牌有像样的联系：对子、听牌或成同花
function connects(hole, board) {
  if (hole[0][0] === hole[1][0] || hole.some((h) => board.some((b) => b[0] === h[0]))) return true;
  return hasDraw(hole, board) || hole.some((h) => board.filter((b) => b[1] === h[1]).length >= (hole[0][1] === hole[1][1] ? 3 : 4));
}

// 根据对手本局的公开行动估计其手牌范围，再用随机模拟计算胜率
function equity(hole, board, opponents, rnd, budget) {
  const used = new Set([...hole, ...board]);
  const deck = DECK.filter((c) => !used.has(c));
  const limits = opponents.map((o) => (o.pfRaises >= 2 ? 0.1 : o.pfRaises === 1 ? 0.3 : o.entered ? 0.6 : 0.95));
  const sims = Math.max(60, Math.round(budget / (opponents.length + 1)));
  let won = 0;
  for (let t = 0; t < sims; t++) {
    let n = deck.length;
    // 抽出的牌换到末尾，不会重复
    const draw = () => { const i = Math.floor(rnd() * n--); [deck[i], deck[n]] = [deck[n], deck[i]]; return deck[n]; };
    const hands = opponents.map((o, i) => {
      for (let tries = 0; ; tries++) {
        const h = [draw(), draw()];
        if (tries >= 10) return h;
        let ok = percentile(h) <= limits[i] || rnd() < 0.05;
        // 翻牌后主动下注过的人多半有牌，但也保留诈唬的可能
        if (ok && o.aggression && board.length >= 3 && rnd() > 0.3) {
          ok = connects(h, board);
        }
        if (ok) return h;
        n += 2;
      }
    });
    const full = board.slice();
    while (full.length < 5) full.push(draw());
    const mine = evaluate([...hole, ...full]).value;
    let ties = 1, lost = false;
    for (const h of hands) {
      const v = evaluate([...h, ...full]).value;
      if (v > mine) { lost = true; break; }
      if (v === mine) ties++;
    }
    if (!lost) won += 1 / ties;
  }
  return won / sims;
}

// ---- 决策 ----
function decide(view, brain, rnd = Math.random, budget = 1200) {
  if (brain.handNo !== view.handNo) { brain.handNo = view.handNo; brain.bluffing = false; }
  const L = view.legal;
  const me = view.players.find((p) => p.id === view.me);
  const c = {
    L, me, rnd, brain, budget, view,
    opponents: view.players.filter((p) => p.inHand && !p.folded && p !== me),
    odds: L.toCall / (view.pot + L.toCall || 1),
    bb: view.config.bb,
    aggr: clamp(brain.aggr + brain.tilt * 0.15, 0, 1),
    bluff: brain.bluff * (1 + brain.tilt * 0.5),
  };
  // 离庄家越近越晚行动，庄家自己最后
  const btn = view.players.find((p) => p.button);
  const order = (p) => (btn ? (p.seat - btn.seat - 1 + MAX_SEATS) % MAX_SEATS : 0);
  c.behind = c.opponents.filter((p) => !p.allIn && order(p) > order(me)).length;
  return view.phase === 'preflop' ? preflop(c) : postflop(c);
}

const passive = (c) => ({ action: c.L.canCheck ? 'check' : 'fold' });
const callOrCheck = (c) => ({ action: c.L.canCheck ? 'check' : 'call' });

// 下注到 target；投入超过大半筹码时干脆全下，避免留下尴尬的零头
function raiseTo(c, target) {
  const { L } = c;
  if (!L.canRaise) return callOrCheck(c);
  const unit = c.view.config.sb;
  let to = clamp(Math.round(target / unit) * unit, L.minTo, L.maxTo);
  if (to > L.maxTo * 0.65) to = L.maxTo;
  return { action: 'raise', amount: to };
}

function preflop(c) {
  const { L, me, rnd, brain, view, bb, odds } = c;
  const q = percentile(me.hole);
  const loose = brain.loose * (1 + brain.tilt * 0.35);
  const seats = view.players.filter((p) => p.inHand).length;
  const stack = (me.chips + me.bet) / bb;
  const raises = view.raises; // 本轮已有的加注次数
  const limpers = c.opponents.filter((p) => p.entered && p.bet <= bb).length;

  // 筹码很短时只在全下和弃牌之间选择
  if (stack <= 10 && L.canRaise) {
    const push = (raises ? 0.12 : seats <= 2 ? 0.5 : 0.3 - Math.min(c.behind, 6) * 0.025) * loose * (stack < 5 ? 1.5 : 1);
    if (q < push) return raiseTo(c, L.maxTo);
    return odds < 0.15 && !L.canCheck ? callOrCheck(c) : passive(c);
  }

  if (raises === 0) {
    // 人越少、位置越靠后，开局加注越宽
    const open = clamp((seats <= 2 ? 0.7 : 0.48 - Math.min(seats - 3, 5) * 0.03 - c.behind * 0.035) * loose, 0.08, 0.85);
    const size = bb * (2.2 + rnd() * 0.8 + limpers);
    if (q < open * (limpers ? 0.6 : 1)) {
      if (rnd() < 0.55 + 0.4 * c.aggr) return raiseTo(c, size);
      return callOrCheck(c);
    }
    if (L.canCheck) return passive(c);
    if (rnd() < 0.05 * c.bluff && c.behind <= 2 && !limpers) return raiseTo(c, size); // 偷盲
    // 跟大盲看牌：便宜或者性格黏人时更常见
    return q < open + brain.sticky * 3 + (odds < 0.27 ? 0.1 : 0) ? callOrCheck(c) : passive(c);
  }

  const cost = L.toCall / (me.chips + me.bet); // 跟注要付出筹码的比例
  const premium = (raises === 1 ? 0.055 : 0.022) * (0.6 + c.aggr * 0.6) * (seats <= 2 ? 2 : 1);
  const target = view.currentBet * (2.4 + rnd() * 0.7) + bb * limpers;
  if (q < premium && rnd() > brain.trap * 0.6) return raiseTo(c, target);
  // 偶尔用中等牌反加注诈唬
  if (raises === 1 && q > 0.1 && q < 0.4 && cost < 0.12 && rnd() < 0.06 * c.bluff) return raiseTo(c, target);
  // 赔率越好跟得越宽，代价越大跟得越紧
  let call = (raises === 1 ? 0.18 : 0.07) * loose * clamp(0.33 / Math.max(odds, 0.05), 0.5, 2) * (seats <= 2 ? 1.6 : 1) + brain.sticky;
  if (cost > 0.25) call = Math.min(call, 0.12 * loose);
  if (cost > 0.6) call = Math.min(call, 0.07 * loose);
  return q < Math.max(call, premium) ? callOrCheck(c) : passive(c);
}

function postflop(c) {
  const { L, me, rnd, brain, view, odds, opponents } = c;
  const n = opponents.length;
  const river = view.board.length === 5;
  const e = equity(me.hole, view.board, opponents, rnd, c.budget);
  const fair = 1 / (n + 1);
  const above = (x) => fair + (1 - fair) * x; // 把阈值按对手人数折算
  const draw = hasDraw(me.hole, view.board);
  const pot = view.pot;
  const last = c.behind === 0;
  // 价值下注与诈唬使用同一套尺寸，不靠大小泄露牌力
  const size = () => { const r = rnd(); return r < 0.35 ? 0.4 + rnd() * 0.1 : r < 0.85 ? 0.6 + rnd() * 0.15 : 0.95 + rnd() * 0.25; };
  const bet = () => raiseTo(c, view.currentBet + size() * (pot + L.toCall));

  // 对手越爱弃牌越值得诈唬，越爱跟注越少诈唬
  const foldRate = opponents.reduce((s, p) => s + (p.folds + 2) / (p.faced + 4), 0) / n;
  const canFold = opponents.every((p) => !p.allIn);
  const bluffRate = canFold ? c.bluff * clamp(foldRate / 0.5, 0.4, 1.6) * (n === 1 ? 1 : n === 2 ? 0.45 : 0.12) * (last ? 1.2 : 0.85) : 0;

  if (L.canCheck) {
    if (e > above(0.28)) {
      brain.bluffing = false;
      if (e > above(0.7) && !river && rnd() < brain.trap) return passive(c); // 慢打
      return rnd() < 0.6 + 0.38 * c.aggr ? bet() : passive(c);
    }
    let p = 0.22 * bluffRate;
    if (draw) p *= 2; // 半诈唬
    if (brain.bluffing) p = 0.5 * Math.min(bluffRate, 1.3); // 继续讲上一条街的故事
    if (e > above(0) && !draw) p *= 0.3; // 有一定摊牌价值就不必诈唬
    if (rnd() < p) { brain.bluffing = true; return bet(); }
    brain.bluffing = false;
    return passive(c);
  }

  const cost = L.toCall / (me.chips + me.bet);
  if (L.canRaise && view.raises < 4 && e > above(view.raises >= 2 ? 0.75 : 0.58)) {
    brain.bluffing = false;
    if (!(!river && rnd() < brain.trap) && rnd() < 0.45 + 0.45 * c.aggr) return bet();
    return callOrCheck(c);
  }
  if (L.canRaise && view.raises === 1 && cost < 0.25 && e < above(0) && rnd() < (draw ? 0.16 : 0.05) * bluffRate) {
    brain.bluffing = true;
    return bet();
  }
  brain.bluffing = false;
  // 跟注要求胜率高于底池赔率；后面还要付钱时多留余地，听牌有隐含赔率则放宽
  let need = odds + (river ? 0 : 0.03) + (cost > 0.5 ? 0.04 : 0) - brain.sticky - brain.tilt * 0.03;
  if (draw && cost < 0.3) need -= 0.06;
  if (e >= need) return callOrCheck(c);
  // 牌力接近时按一定频率抓诈，避免被人无脑下注赶走
  if (n === 1 && e > need - 0.1 && rnd() < 0.3) return callOrCheck(c);
  return passive(c);
}

// 每局结束后更新情绪；返回是否主动亮出成功的诈唬
function afterHand(brain, lost, bigBlind, wonUncontested, rnd = Math.random) {
  brain.tilt = lost > 40 * bigBlind ? 1 : Math.max(0, brain.tilt - 0.2);
  return wonUncontested && brain.bluffing && rnd() < 0.25;
}

module.exports = { createBrain, decide, afterHand, percentile, hasDraw, equity, NAMES, STYLES };
