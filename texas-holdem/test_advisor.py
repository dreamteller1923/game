import random
import unittest
from unittest import mock

import server
from advisor import advise
from bot import Brain, decide
from engine import DECK, Game, GameError


def deal(n, deck, chips=2000):
    g = Game(make_deck=lambda: deck.split()[::-1] + [])
    players = [g.join(f'P{i}') for i in range(n)]
    for p in players:
        p.chips = chips
    g.start_hand()
    return (g, *players)


class Advisor(unittest.TestCase):
    def test_known_odds(self):
        # 两人局 P0 是庄家，先发给 P1
        g, a, b = deal(2, '7h As 2c Ad 5h 9c 8d 3s 4h Kd 4c Qs')
        r = advise(g.bot_view(a.id))
        self.assertAlmostEqual(r['win'], 0.85, delta=0.025)      # AA 对随机牌约 85%
        self.assertEqual(r['action'], 'raise')
        self.assertIsNone(advise(g.bot_view(b.id))['action'])    # 没轮到时只给胜率
        self.assertAlmostEqual(advise(g.bot_view(b.id))['win'], 0.35, delta=0.03)     # 72o 约 35%

    def test_call_follows_pot_odds(self):
        for size, action in ((20, 'call'), (1980, 'fold')):
            # P0：J 高牌，没有成对，面对小注与超大注
            g, a, b = deal(2, 'Kh Js Kd 6d 2c Ac 9d 3s 4h Qd 4c 2s')
            g.act(a.id, 'call')
            g.act(b.id, 'check')
            g.advance()
            g.act(b.id, 'raise', size)
            r = advise(g.bot_view(a.id))
            self.assertAlmostEqual(r['odds'], size / (40 + 2 * size))
            self.assertAlmostEqual(r['passive'], r['win'] * (40 + 2 * size) - size)
            self.assertEqual(r['action'], action, r)

    def test_nuts_on_river(self):
        g, a, b = deal(2, '2h As 3d Ks 2c Qs Js Ts 4h 5d 4c 6h')
        g.act(a.id, 'call')
        g.act(b.id, 'check')
        for _ in range(2):
            g.advance()
            g.act(b.id, 'check')
            g.act(a.id, 'check')
        g.advance()
        g.act(b.id, 'check')
        r = advise(g.bot_view(a.id))
        self.assertEqual((r['win'], r['action'], r['amount']), (1, 'raise', 40))

    def test_uses_no_hidden_cards(self):
        """换掉对手的底牌，建议不变。"""
        g, a, b = deal(2, '7h As 2c Ks 5h 9c 8d 3s 4h Kd 4c Qs')
        g.act(a.id, 'call')
        g.act(b.id, 'check')
        g.advance()
        before = advise(g.bot_view(a.id))
        b.hole = ['Ah', 'Ac']
        self.assertEqual(advise(g.bot_view(a.id)), before)

    def test_advice_is_legal_and_beats_bots(self):
        rnd = random.Random(3)
        g = Game(make_deck=lambda: rnd.sample(DECK, 52))
        me = g.join('我')
        brains = {g.join(f'电脑{i}', True).id: Brain(rnd) for i in range(2)}
        net, actions = 0, {}
        for _ in range(250):
            for p in g.players:
                p.chips = rnd.choice((300, 2000, 2000))
            start = me.chips
            g.start_hand()
            while g.wait != 'hand':
                if g.wait:
                    g.advance()
                elif g.turn == me.id:
                    r = advise(g.bot_view(me.id))
                    actions[r['action']] = actions.get(r['action'], 0) + 1
                    g.act(me.id, r['action'], r.get('amount'))   # 非法建议会抛错
                else:
                    g.act(g.turn, *decide(g.bot_view(g.turn), brains[g.turn], rnd, 240))
            net += (me.chips - start) / 20
            g.advance()
        print(f'照建议打三人局：每百局 {net / 2.5:+.0f} 个大盲，{actions}')
        self.assertEqual(set(actions), {'fold', 'check', 'call', 'raise'})

    def test_only_against_bots(self):
        t = server.Table()
        token = t.handle({'type': 'join', 'name': '人'})['token']
        t.connect(token)
        t.handle({'type': 'addBot', 'token': token})
        me = t.player(token)
        t.game.start_hand()
        self.assertEqual(t.advice_for(me), {'available': True, 'on': False, 'result': None})
        t.handle({'type': 'advice', 'token': token, 'on': True})
        with mock.patch.object(server, 'advise', wraps=advise) as spy:
            for _ in range(3):
                self.assertTrue(0 < t.advice_for(me)['result']['win'] < 1)
            self.assertEqual(spy.call_count, 1)                  # 局面不变时不重复计算
        t.handle({'type': 'advice', 'token': token, 'on': False})
        self.assertIsNone(t.advice_for(me)['result'])
        t.handle({'type': 'advice', 'token': token, 'on': True})
        t.handle({'type': 'join', 'name': '朋友'})
        self.assertEqual(t.advice_for(me), {'available': False})
        self.assertEqual(t.advice_for(None), {'available': False})


if __name__ == '__main__':
    unittest.main()
