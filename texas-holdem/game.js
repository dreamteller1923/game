'use strict';
// 德州扑克规则引擎：不涉及网络与计时，方便单独测试。
const { randomInt, randomUUID } = require('crypto');

const MAX_SEATS = 9;
const STREETS = ['preflop', 'flop', 'turn', 'river'];
const STREET_NAMES = { preflop: '翻牌前', flop: '翻牌', turn: '转牌', river: '河牌' };
const HAND_NAMES = ['高牌', '一对', '两对', '三条', '顺子', '同花', '葫芦', '四条', '同花顺', '皇家同花顺'];

// 牌用两个字符表示，如 "As"、"Td"
const RANKS = '23456789TJQKA';
const rankOf = (c) => RANKS.indexOf(c[0]) + 2;

function newDeck() {
  const deck = [];
  for (const r of RANKS) for (const s of 'shdc') deck.push(r + s);
  for (let i = deck.length - 1; i > 0; i--) {
    const j = randomInt(i + 1);
    [deck[i], deck[j]] = [deck[j], deck[i]];
  }
  return deck;
}

function score5(cards) {
  const ranks = cards.map(rankOf).sort((a, b) => b - a);
  const count = new Map();
  for (const r of ranks) count.set(r, (count.get(r) || 0) + 1);
  // 先按张数、再按点数排序，得到比较用的顺序
  const groups = [...count].sort((a, b) => b[1] - a[1] || b[0] - a[0]);
  const shape = groups.map((g) => g[1]).join('');
  let order = groups.map((g) => g[0]);
  const flush = cards.every((c) => c[1] === cards[0][1]);
  let straight = false;
  if (groups.length === 5) {
    if (ranks[0] - ranks[4] === 4) straight = true;
    else if (ranks[0] === 14 && ranks[1] === 5) { straight = true; order = [5, 4, 3, 2, 1]; }
  }
  let cat = 0;
  if (straight && flush) cat = order[0] === 14 ? 9 : 8;
  else if (shape === '41') cat = 7;
  else if (shape === '32') cat = 6;
  else if (flush) cat = 5;
  else if (straight) cat = 4;
  else if (shape === '311') cat = 3;
  else if (shape === '221') cat = 2;
  else if (shape === '2111') cat = 1;
  let value = cat;
  for (let i = 0; i < 5; i++) value = value * 15 + (order[i] || 0);
  return { value, cat };
}

// 从 5~7 张牌中选出最大的 5 张
function evaluate(cards) {
  let best = null;
  const pick = (start, chosen) => {
    if (chosen.length === 5) {
      const s = score5(chosen);
      if (!best || s.value > best.value) best = { value: s.value, name: HAND_NAMES[s.cat], cards: chosen.slice() };
      return;
    }
    for (let i = start; i <= cards.length - (5 - chosen.length); i++) {
      chosen.push(cards[i]);
      pick(i + 1, chosen);
      chosen.pop();
    }
  };
  pick(0, []);
  return best;
}

class Game {
  constructor(opts = {}) {
    this.config = { sb: 10, bb: 20, stack: 2000, seconds: 30, ...opts.config };
    this.makeDeck = opts.makeDeck || newDeck;
    this.log = opts.log || (() => {});
    this.players = []; // 按加入顺序
    this.handNo = 0;
    this.button = -1;
    this.seq = 0; // 每次轮到新玩家或进入新等待阶段时递增，供计时器判断
    this.resetTable();
  }

  resetTable() {
    this.phase = 'idle';
    this.wait = null; // null | 'street'（等待发下一条街） | 'hand'（等待下一局）
    this.turn = null; // 当前行动玩家 id
    this.board = [];
    this.runout = false;
    this.result = null;
    this.currentBet = 0;
    this.minRaise = this.config.bb;
    this.raises = 0; // 本条街的下注/加注次数
    this.sbId = this.bbId = null;
    for (const p of this.players) this.resetPlayer(p);
  }

  resetPlayer(p) {
    Object.assign(p, { inHand: false, folded: false, allIn: false, hole: [], bet: 0, total: 0, actedAt: null, last: '', shown: false, entered: false, pfRaises: 0, aggression: 0 });
  }

  // ---- 玩家管理 ----
  get(id) { return this.players.find((p) => p.id === id); }
  bySeat() { return this.players.slice().sort((a, b) => a.seat - b.seat); }

  // 从 seat 的下一位开始顺时针排列
  after(seat, list) {
    const n = MAX_SEATS;
    const d = (p) => (p.seat - seat - 1 + 2 * n) % n;
    return list.slice().sort((a, b) => d(a) - d(b));
  }

  join(name, bot = false) {
    name = String(name || '').replace(/\s+/g, ' ').trim().slice(0, 12);
    if (!name) throw new Error('请输入昵称');
    if (this.players.some((p) => !p.leaving && p.name === name)) throw new Error('这个昵称已经有人用了');
    const taken = new Set(this.players.map((p) => p.seat));
    let seat = 0;
    while (taken.has(seat)) seat++;
    if (seat >= MAX_SEATS) throw new Error('座位已满（最多 9 人）');
    const p = { id: randomUUID(), name, seat, chips: this.config.stack, buyIn: this.config.stack, connected: true, sitOut: false, leaving: false, timeouts: 0, bot, faced: 0, folds: 0 };
    this.resetPlayer(p);
    this.players.push(p);
    this.log(`${bot ? '电脑 ' : ''}${name} 入座`);
    return p;
  }

  leave(id) {
    const p = this.get(id);
    if (!p || p.leaving) return;
    p.leaving = true;
    this.log(`${p.name} 离开了牌桌`);
    if (this.phase === 'idle' || !p.inHand) { this.players = this.players.filter((x) => x !== p); return; }
    // 已全下的玩家离开后手牌仍参与比牌，其余情况视为弃牌
    if (this.wait !== 'hand' && !p.folded && !p.allIn) {
      const wasTurn = this.turn === p.id;
      p.folded = true;
      p.last = '弃牌';
      this.progress(wasTurn ? p.seat : null);
    }
  }

  rebuy(id) {
    const p = this.get(id);
    if (!p) return;
    if (p.chips > 0 || (p.inHand && !p.folded && this.wait !== 'hand')) throw new Error('筹码输光后才能补充');
    p.chips += this.config.stack;
    p.buyIn += this.config.stack;
    p.sitOut = false;
    this.log(`${p.name} 补充了 ${this.config.stack} 筹码`);
  }

  setConfig(c) {
    const int = (v, lo, hi, label) => {
      if (!Number.isInteger(v) || v < lo || v > hi) throw new Error(`${label}应为 ${lo}~${hi} 的整数`);
      return v;
    };
    const sb = int(c.sb, 1, 100000, '小盲');
    const bb = int(c.bb, sb, 200000, '大盲');
    const stack = int(c.stack, bb * 2, 10000000, '初始筹码');
    const seconds = int(c.seconds, 10, 300, '思考时间');
    if (this.phase !== 'idle') throw new Error('请先暂停，等本局结束后再改设置');
    this.config = { sb, bb, stack, seconds };
    if (this.handNo === 0) for (const p of this.players) p.chips = p.buyIn = stack;
    this.log(`设置：盲注 ${sb}/${bb}，筹码 ${stack}，思考 ${seconds} 秒`);
  }

  // ---- 牌局流程 ----
  eligible() { return this.players.filter((p) => p.chips > 0 && !p.sitOut && !p.leaving && p.connected); }
  live() { return this.players.filter((p) => p.inHand && !p.folded); }
  actors() { return this.live().filter((p) => !p.allIn); }
  pot() { return this.players.reduce((s, p) => s + p.total, 0); }

  startHand() {
    if (this.phase !== 'idle') return false;
    const list = this.eligible();
    if (list.length < 2) return false;
    this.resetTable();
    this.handNo++;
    this.deck = this.makeDeck();
    const order = this.after(this.button, list);
    this.button = order[0].seat;
    const ring = this.after(this.button, list); // 小盲在首位，庄家在末位
    for (const p of list) { p.inHand = true; p.startChips = p.chips; }
    for (let i = 0; i < 2; i++) for (const p of ring) p.hole.push(this.deck.pop());
    // 两人对局时庄家为小盲
    const [sb, bb] = list.length === 2 ? [ring[1], ring[0]] : [ring[0], ring[1]];
    this.phase = 'preflop';
    this.log(`—— 第 ${this.handNo} 局 ——`);
    this.put(sb, this.config.sb);
    this.put(bb, this.config.bb);
    sb.last = sb.allIn ? '全下' : '小盲';
    bb.last = bb.allIn ? '全下' : '大盲';
    this.sbId = sb.id;
    this.bbId = bb.id;
    this.currentBet = this.config.bb;
    this.minRaise = this.config.bb;
    this.progress(bb.seat);
    return true;
  }

  put(p, amount) {
    amount = Math.min(amount, p.chips);
    p.chips -= amount;
    p.bet += amount;
    p.total += amount;
    if (p.chips === 0) p.allIn = true;
    return amount;
  }

  // 当前玩家可做的操作
  legal(id) {
    if (this.turn !== id) return null;
    const p = this.get(id);
    const toCall = Math.min(this.currentBet - p.bet, p.chips);
    const max = p.bet + p.chips;
    // 不足额的全下不会让已行动过的玩家重新获得加注权
    const reopened = p.actedAt === null || this.currentBet - p.actedAt >= this.minRaise;
    const canRaise = reopened && max > this.currentBet && this.actors().length > 1;
    return { toCall, canCheck: toCall === 0, canRaise, minTo: Math.min(this.currentBet + this.minRaise, max), maxTo: max };
  }

  act(id, type, amount) {
    const p = this.get(id);
    const l = this.legal(id);
    if (!l) throw new Error('还没轮到你');
    const preflop = this.phase === 'preflop';
    const faced = !preflop && l.toCall > 0;
    if (type === 'fold') {
      p.folded = true;
      p.last = '弃牌';
    } else if (type === 'check') {
      if (!l.canCheck) throw new Error('现在不能过牌');
      p.last = '过牌';
    } else if (type === 'call') {
      if (l.canCheck) throw new Error('无需跟注');
      const n = this.put(p, l.toCall);
      p.last = p.allIn ? `全下 ${p.bet}` : `跟注 ${n}`;
    } else if (type === 'raise') {
      if (!l.canRaise) throw new Error('现在不能加注');
      if (!Number.isInteger(amount) || amount < l.minTo || amount > l.maxTo) throw new Error(`加注额应在 ${l.minTo}~${l.maxTo} 之间`);
      const opening = this.currentBet === 0;
      const size = amount - this.currentBet;
      this.put(p, amount - p.bet);
      if (size >= this.minRaise) this.minRaise = size;
      this.currentBet = amount;
      this.raises++;
      if (preflop) p.pfRaises++; else p.aggression++;
      p.last = p.allIn ? `全下 ${amount}` : `${opening ? '下注' : '加注到'} ${amount}`;
    } else {
      throw new Error('未知操作');
    }
    if (faced) { p.faced++; if (type === 'fold') p.folds++; }
    if (preflop && (type === 'call' || type === 'raise')) p.entered = true;
    p.actedAt = this.currentBet;
    this.log(`${p.name} ${p.last}`);
    this.progress(p.seat);
  }

  // 检查本局/本街是否结束，否则轮到下一位。seat 为 null 表示保持当前行动者。
  progress(seat) {
    const live = this.live();
    if (live.length === 1) return this.finish([{ amount: 0, players: live }], false);
    if (this.wait) return;
    const actors = this.actors();
    let need = actors.filter((p) => p.actedAt === null || p.bet < this.currentBet);
    if (actors.length === 1) {
      const others = Math.max(...live.filter((p) => p !== actors[0]).map((p) => p.bet));
      if (actors[0].bet >= others) need = [];
    }
    if (need.length) {
      if (seat !== null) { this.turn = this.after(seat, need)[0].id; this.seq++; }
      return;
    }
    this.turn = null;
    this.refund();
    this.wait = 'street';
    this.seq++;
    if (this.actors().length <= 1) {
      this.runout = true;
      for (const p of live) p.shown = true;
    }
  }

  // 退回没有人跟的那部分下注
  refund() {
    const [a, b] = this.players.filter((p) => p.inHand).sort((x, y) => y.total - x.total);
    const extra = a.total - b.total;
    if (extra <= 0) return;
    a.total -= extra;
    a.bet = Math.max(0, a.bet - extra);
    a.chips += extra;
    a.allIn = false;
  }

  // 等待结束后由外部调用：发下一条街 / 比牌 / 清桌
  advance() {
    if (this.wait === 'hand') {
      this.players = this.players.filter((p) => !p.leaving);
      this.resetTable();
      this.seq++;
      return;
    }
    if (this.wait !== 'street') return;
    this.wait = null;
    if (this.phase === 'river') return this.finish(this.buildPots(), true);
    for (const p of this.players) {
      p.bet = 0;
      p.actedAt = null;
      if (p.inHand && !p.folded && !p.allIn) p.last = '';
    }
    this.currentBet = 0;
    this.raises = 0;
    this.minRaise = this.config.bb;
    this.phase = STREETS[STREETS.indexOf(this.phase) + 1];
    this.deck.pop(); // 烧牌
    for (let i = this.phase === 'flop' ? 3 : 1; i > 0; i--) this.board.push(this.deck.pop());
    this.log(`${STREET_NAMES[this.phase]}：${this.board.map(prettyCard).join(' ')}`);
    if (this.runout) { this.wait = 'street'; this.seq++; } else this.progress(this.button);
  }

  // 主池与边池
  buildPots() {
    const live = this.live();
    const levels = [...new Set(live.map((p) => p.total))].sort((a, b) => a - b);
    const pots = [];
    let prev = 0;
    for (const lv of levels) {
      const amount = this.players.reduce((s, p) => s + Math.max(0, Math.min(p.total, lv) - prev), 0);
      pots.push({ amount, players: live.filter((p) => p.total >= lv) });
      prev = lv;
    }
    // 中途离开者可能投入得比所有在局者都多，余额并入最后一个池
    pots[pots.length - 1].amount += this.pot() - pots.reduce((s, x) => s + x.amount, 0);
    return pots;
  }

  finish(pots, showdown) {
    this.turn = null;
    if (!showdown) { this.refund(); pots[0].amount = this.pot(); }
    const hands = new Map();
    if (showdown) for (const p of this.live()) { p.shown = true; hands.set(p.id, evaluate([...p.hole, ...this.board])); }
    const won = new Map();
    for (const pot of pots) {
      let winners = pot.players;
      if (showdown) {
        const top = Math.max(...winners.map((p) => hands.get(p.id).value));
        winners = winners.filter((p) => hands.get(p.id).value === top);
      }
      const share = Math.floor(pot.amount / winners.length);
      let odd = pot.amount % winners.length; // 零头从庄家左手边开始分
      for (const p of this.after(this.button, winners)) {
        const n = share + (odd-- > 0 ? 1 : 0);
        p.chips += n;
        won.set(p.id, (won.get(p.id) || 0) + n);
      }
    }
    this.result = {
      showdown,
      pot: this.pot(),
      winners: [...won].map(([id, amount]) => {
        const h = hands.get(id);
        const p = this.get(id);
        this.log(`${p.name} 赢得 ${amount}${h ? `（${h.name}）` : ''}`);
        return { id, name: p.name, amount, hand: h ? h.name : null, cards: h ? h.cards : [] };
      }),
      hands: Object.fromEntries([...hands].map(([id, h]) => [id, h.name])),
    };
    for (const p of this.players) { p.bet = 0; p.total = 0; }
    this.wait = 'hand';
    this.seq++;
  }

  show(id) {
    const p = this.get(id);
    if (!p || this.wait !== 'hand' || !p.inHand) throw new Error('现在不能亮牌');
    if (!p.shown) this.log(`${p.name} 亮牌 ${p.hole.map(prettyCard).join(' ')}`);
    p.shown = true;
  }

  // 给电脑玩家的局面：与真人看到的相同，另附从公开行动统计出的数据
  botView(id) {
    const v = this.view(id);
    v.raises = this.raises;
    for (const p of v.players) {
      const { entered, pfRaises, aggression, faced, folds } = this.get(p.id);
      Object.assign(p, { entered, pfRaises, aggression, faced, folds });
    }
    return v;
  }

  // 生成发给某位玩家的局面，不含其他人未亮出的底牌
  view(id) {
    const me = this.get(id);
    return {
      config: this.config, handNo: this.handNo, phase: this.phase, wait: this.wait, turn: this.turn,
      board: this.board, pot: this.result ? this.result.pot : this.pot(), currentBet: this.currentBet,
      result: this.result, runout: this.runout, me: me ? me.id : null, legal: me ? this.legal(id) : null,
      myHand: me && me.inHand && !me.folded && this.board.length >= 3 ? evaluate([...me.hole, ...this.board]).name : null,
      players: this.bySeat().map((p) => ({
        id: p.id, name: p.name, seat: p.seat, chips: p.chips, net: p.chips + p.total - p.buyIn,
        bot: p.bot, connected: p.connected, sitOut: p.sitOut, leaving: p.leaving,
        inHand: p.inHand, folded: p.folded, allIn: p.allIn, bet: p.bet, last: p.last,
        hole: p.inHand ? (p.shown || p.id === id ? p.hole : ['', '']) : [], shown: p.shown,
        button: this.phase !== 'idle' && p.seat === this.button,
        blind: p.id === this.sbId ? 'SB' : p.id === this.bbId ? 'BB' : '',
      })),
    };
  }
}

function prettyCard(c) {
  return { s: '♠', h: '♥', d: '♦', c: '♣' }[c[1]] + (c[0] === 'T' ? '10' : c[0]);
}

module.exports = { Game, evaluate, newDeck, MAX_SEATS };
