'use strict';
// 运行：node --test
const test = require('node:test');
const assert = require('node:assert');
const { Game, evaluate } = require('./game');

const ev = (s) => evaluate(s.split(' '));
const setup = (stacks, deck) => {
  const g = new Game({ config: { sb: 10, bb: 20 }, ...(deck && { makeDeck: () => deck.split(' ').reverse() }) });
  return [g, ...stacks.map((c, i) => { const p = g.join('P' + i); p.chips = c; return p; })];
};
const run = (g) => { while (g.wait === 'street') g.advance(); };

test('牌型识别与比较', () => {
  const order = [
    ['As Kd 9h 7c 5s 3d 2h', '高牌'], ['As Ad 9h 7c 5s 3d 2h', '一对'], ['As Ad 9h 9c 5s 5d 2h', '两对'],
    ['As Ad Ah 9c 5s 3d 2h', '三条'], ['As 2d 3h 4c 5s Kd Kh', '顺子'], ['2d 3h 4c 5s 6s Kd Kh', '顺子'],
    ['As 9s 7s 3s 2s Ad Ah', '同花'], ['As Ad Ah 9c 9s 9d 2h', '葫芦'], ['2s 2d 2h 2c As Ad Ah', '四条'],
    ['As 2s 3s 4s 5s 6d 7h', '同花顺'], ['As Ks Qs Js Ts 9s 8s', '皇家同花顺'],
  ];
  let prev = -1;
  for (const [cards, name] of order) {
    const h = ev(cards);
    assert.equal(h.name, name, cards);
    assert.ok(h.value > prev, cards);
    prev = h.value;
  }
  assert.equal(ev('As Kd Qh Jc Ts 2d 3h').value, ev('Ad Ks Qh Jc Ts 4d 5h').value);
  assert.ok(ev('As Ad Kh 7c 5s').value > ev('Ah Ac Qh 7c 5s').value);
});

test('两人局庄家下小盲并先行动，大盲有加注权', () => {
  const [g, a, b] = setup([1000, 1000]);
  g.startHand();
  assert.equal(g.button, a.seat);
  assert.deepEqual([a.bet, b.bet], [10, 20]);
  assert.equal(g.turn, a.id);
  g.act(a.id, 'call');
  assert.equal(g.turn, b.id);
  assert.ok(g.legal(b.id).canRaise);
  g.act(b.id, 'check');
  g.advance();
  assert.equal(g.board.length, 3);
  assert.equal(g.turn, b.id);
});

test('主池与边池分配', () => {
  // 庄 P0；发牌顺序 P1 P2 P0。P1=AA(短) P2=KK P0=QQ
  const [g, p0, p1, p2] = setup([1000, 100, 500], 'As Ks Qs Ad Kd Qd 2c 3c 7h 8d 4c 9s 5c Jh');
  g.startHand();
  g.act(p0.id, 'raise', 1000);
  g.act(p1.id, 'call');
  g.act(p2.id, 'call');
  assert.equal(p0.chips, 500); // 多出的 500 无人跟，退回
  run(g);
  assert.deepEqual([p0.chips, p1.chips, p2.chips], [500, 300, 800]);
});

test('不足额全下不重开加注权', () => {
  const [g, p0, p1, p2] = setup([1000, 150, 1000]);
  g.startHand();
  g.act(p0.id, 'raise', 100);
  assert.throws(() => g.act(p1.id, 'raise', 120));
  g.act(p1.id, 'raise', 150);
  assert.ok(g.legal(p2.id).canRaise);
  assert.equal(g.legal(p2.id).minTo, 230);
  g.act(p2.id, 'call');
  assert.equal(g.turn, p0.id);
  assert.equal(g.legal(p0.id).canRaise, false);
});

test('弃牌到只剩一人时直接获胜且不亮牌', () => {
  const [g, p0, p1, p2] = setup([1000, 1000, 1000]);
  g.startHand();
  g.act(p0.id, 'fold');
  g.act(p1.id, 'fold');
  assert.equal(p2.chips, 1010);
  assert.equal(g.result.showdown, false);
  assert.deepEqual(g.view(p0.id).players[2].hole, ['', '']);
});

test('其他玩家与旁观者看不到底牌', () => {
  const [g, p0, p1] = setup([1000, 1000]);
  g.startHand();
  const text = JSON.stringify(g.view(p0.id));
  for (const c of p0.hole) assert.ok(text.includes(`"${c}"`));
  for (const c of p1.hole) assert.ok(!text.includes(`"${c}"`));
  for (const c of [...p0.hole, ...p1.hole]) assert.ok(!JSON.stringify(g.view(null)).includes(`"${c}"`));
});

test('随机对局：筹码守恒且不会卡死', () => {
  const rnd = (n) => Math.floor(Math.random() * n);
  for (let t = 0; t < 400; t++) {
    const [g] = setup(Array.from({ length: 2 + rnd(8) }, () => 1 + rnd(1500)));
    const sum = () => g.players.reduce((s, p) => s + p.chips + p.total, 0);
    const total = sum();
    for (let h = 0; h < 15 && g.startHand(); h++) {
      let steps = 0;
      while (g.wait !== 'hand') {
        assert.ok(++steps < 500, '牌局卡死');
        if (g.wait) { g.advance(); }
        else {
          const l = g.legal(g.turn);
          const r = rnd(10);
          if (rnd(60) === 0) g.leave(g.players[rnd(g.players.length)].id);
          else if (l.canRaise && r < 3) g.act(g.turn, 'raise', r ? l.minTo : l.minTo + rnd(l.maxTo - l.minTo + 1));
          else if (r === 3) g.act(g.turn, 'fold');
          else g.act(g.turn, l.canCheck ? 'check' : 'call');
        }
        assert.equal(sum(), total);
        assert.ok(g.players.every((p) => p.chips >= 0));
      }
      // 离开者会带走筹码，这里只检验没有离开者的牌桌
      if (g.players.some((p) => p.leaving)) break;
      g.advance();
    }
  }
});
