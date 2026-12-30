'use strict';
// 测试辅助：可复现的模拟对局
const assert = require('node:assert');
const { Game } = require('./game');
const { createBrain, decide, afterHand } = require('./bot');

// 用固定种子，保证结果可复现
const seeded = (a) => () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
function deckFrom(rnd) {
  const d = [...'23456789TJQKA'].flatMap((r) => [...'shdc'].map((s) => r + s));
  for (let i = 51; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [d[i], d[j]] = [d[j], d[i]]; }
  return d;
}

// players: 每个元素是 null（电脑）或一个策略函数；每局重置筹码，返回各自净赢的大盲数与统计
function play(players, hands, seed) {
  const rnd = seeded(seed);
  const g = new Game({ config: { sb: 10, bb: 20, stack: 2000 }, makeDeck: () => deckFrom(rnd) });
  const seats = players.map((f, i) => ({ p: g.join('P' + i, !f), f, brain: createBrain(rnd), net: 0 }));
  const stat = { bluffs: 0, bets: 0, folds: 0, acts: 0, vpip: 0, dealt: 0 };
  for (let h = 0; h < hands; h++) {
    for (const s of seats) s.p.chips = 2000;
    assert.ok(g.startHand());
    let steps = 0;
    while (g.wait !== 'hand') {
      assert.ok(++steps < 400, '牌局卡死');
      if (g.wait) { g.advance(); continue; }
      const s = seats.find((x) => x.p.id === g.turn);
      const l = g.legal(g.turn);
      const d = s.f ? s.f(l, rnd) : decide(g.botView(g.turn), s.brain, rnd, 240);
      if (!s.f) {
        stat.acts++;
        if (d.action === 'fold') stat.folds++;
        if (d.action === 'raise' && g.phase !== 'preflop') { stat.bets++; if (s.brain.bluffing) stat.bluffs++; }
        assert.ok(!(d.action === 'fold' && l.canCheck), '能过牌时不应弃牌');
      }
      g.act(g.turn, d.action, d.amount); // 非法操作会抛错
    }
    for (const s of seats) {
      if (!s.f) { stat.dealt++; if (s.p.entered) stat.vpip++; }
      s.net += (s.p.chips - 2000) / 20;
      afterHand(s.brain, 2000 - s.p.chips, 20, false, rnd);
    }
    assert.equal(seats.reduce((t, s) => t + s.p.chips, 0), 2000 * seats.length);
    g.advance();
  }
  return { net: seats.map((s) => s.net), stat };
}
module.exports = { seeded, play };
