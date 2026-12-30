'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { Game } = require('./game');
const { percentile, hasDraw, equity } = require('./bot');
const { seeded, play } = require('./sim-helper');

const station = (l) => ({ action: l.canCheck ? 'check' : 'call' });
const maniac = (l, rnd) => (l.canRaise && rnd() < 0.5 ? { action: 'raise', amount: Math.min(l.maxTo, l.minTo * 2) } : station(l));

test('起手牌强度与听牌判断', () => {
  assert.ok(percentile(['As', 'Ad']) < percentile(['Ks', 'Kd']));
  assert.ok(percentile(['As', 'Ks']) < 0.05);
  assert.ok(percentile(['7s', '2d']) > 0.85);
  assert.ok(hasDraw(['As', '9s'], ['2s', '7s', 'Kd']));
  assert.ok(hasDraw(['8s', '9d'], ['Th', 'Js', '2d']));
  assert.ok(!hasDraw(['As', '9d'], ['2s', '7h', 'Kd']));
});

test('模拟胜率接近理论值', () => {
  const o = { pfRaises: 0, entered: false, aggression: 0 };
  const e = equity(['As', 'Ad'], [], [o], seeded(1), 8000);
  assert.ok(e > 0.8 && e < 0.9, String(e));
  assert.equal(equity(['As', 'Ks'], ['Qs', 'Js', 'Ts'], [o], seeded(1), 200), 1);
});

test('不接触他人底牌', () => {
  const g = new Game();
  const a = g.join('A', true), b = g.join('B');
  g.startHand();
  const text = JSON.stringify(g.botView(a.id));
  for (const c of b.hole) assert.ok(!text.includes(`"${c}"`));
});

test('一对一能赢过只会跟注的对手', () => {
  const r = play([null, station], 700, 11);
  console.log('对跟注型：每百局赢', (r.net[0] / 7).toFixed(0), '个大盲');
  assert.ok(r.net[0] > 0);
});

test('一对一能赢过乱加注的对手', () => {
  const r = play([null, maniac], 700, 12);
  console.log('对乱加注型：每百局赢', (r.net[0] / 7).toFixed(0), '个大盲');
  assert.ok(r.net[0] > 0);
});
