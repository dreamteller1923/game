'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { play } = require('./sim-helper');

test('六人电脑局：操作合法、松紧适中、确有诈唬', () => {
  const { stat: s } = play([null, null, null, null, null, null], 500, 13);
  const vpip = s.vpip / s.dealt, bluff = s.bluffs / s.bets;
  console.log(`入池率 ${(vpip * 100).toFixed(0)}%，翻牌后下注中诈唬占 ${(bluff * 100).toFixed(0)}%`);
  assert.ok(vpip > 0.15 && vpip < 0.5, '入池率 ' + vpip);
  assert.ok(bluff > 0.1 && bluff < 0.45, '诈唬占比 ' + bluff);
});
