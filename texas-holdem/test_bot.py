import random
import unittest

from bot import STYLES, Brain, decide, equity, has_draw, percentile
from engine import DECK, Game


def play(players, hands, seed):
    """players 中 None 是电脑，否则是一个策略函数。每局重置筹码，返回各自净赢的大盲数与统计。"""
    rnd = random.Random(seed)
    g = Game(make_deck=lambda: rnd.sample(DECK, 52))
    seats = {g.join(f'P{i}', not f).id: [f, Brain(rnd), 0] for i, f in enumerate(players)}
    stat = dict.fromkeys(('bets', 'bluffs', 'vpip', 'dealt'), 0)
    for _ in range(hands):
        for p in g.players:
            p.chips = 2000
        assert g.start_hand()
        steps = 0
        while g.wait != 'hand':
            steps += 1
            assert steps < 400, '牌局卡死'
            if g.wait:
                g.advance()
                continue
            strategy, brain, _net = seats[g.turn]
            rules = g.legal(g.turn)
            if strategy:
                move = strategy(rules, rnd)
            else:
                move = decide(g.bot_view(g.turn), brain, rnd, 240)
                assert not (move[0] == 'fold' and rules['canCheck']), '能过牌时不应弃牌'
                if move[0] == 'raise' and g.phase != 'preflop':
                    stat['bets'] += 1
                    stat['bluffs'] += brain.bluffing
            g.act(g.turn, *move)                         # 非法操作会抛错
        assert sum(p.chips for p in g.players) == 2000 * len(players)
        for p in g.players:
            seat = seats[p.id]
            if not seat[0]:
                stat['dealt'] += 1
                stat['vpip'] += p.entered
            seat[2] += (p.chips - 2000) / 20
            seat[1].after_hand(2000 - p.chips, 20, False, rnd)
        g.advance()
    return [s[2] for s in seats.values()], stat


def station(rules, rnd):
    return ('check' if rules['canCheck'] else 'call'), None


def maniac(rules, rnd):
    if rules['canRaise'] and rnd.random() < 0.5:
        return 'raise', min(rules['maxTo'], rules['minTo'] * 2)
    return station(rules, rnd)


class Bot(unittest.TestCase):
    def test_hand_reading(self):
        self.assertLess(percentile(['As', 'Ad']), percentile(['Ks', 'Kd']))
        self.assertLess(percentile(['As', 'Ks']), 0.05)
        self.assertGreater(percentile(['7s', '2d']), 0.85)
        self.assertTrue(has_draw(['As', '9s'], ['2s', '7s', 'Kd']))
        self.assertTrue(has_draw(['8s', '9d'], ['Th', 'Js', '2d']))
        self.assertFalse(has_draw(['As', '9d'], ['2s', '7h', 'Kd']))

    def test_equity(self):
        o = dict(pfRaises=0, entered=False, aggression=0)
        self.assertTrue(0.8 < equity(['As', 'Ad'], [], [o], random.Random(1), 8000) < 0.9)
        self.assertEqual(equity(['As', 'Ks'], ['Qs', 'Js', 'Ts'], [o], random.Random(1), 200), 1)

    def test_beats_simple_opponents(self):
        for name, f in (('只会跟注', station), ('乱加注', maniac)):
            net, _ = play([None, f], 700, 11)
            print(f'对{name}的对手：每百局赢 {net[0] / 7:.0f} 个大盲')
            self.assertGreater(net[0], 0, name)

    def test_six_bots(self):
        _, s = play([None] * 6, 500, 13)
        vpip, bluff = s['vpip'] / s['dealt'], s['bluffs'] / s['bets']
        print(f'六人局：入池率 {vpip:.0%}，翻牌后下注中诈唬占 {bluff:.0%}')
        self.assertTrue(0.15 < vpip < 0.5)
        self.assertTrue(0.1 < bluff < 0.45)

    def test_big_stack_and_boredom(self):
        """筹码领先或连续弃牌后，入池更多。"""
        def entered(chips, bored):
            rnd, count = random.Random(6), 0
            brain = Brain(rnd)
            brain.switch(rnd, ['稳健'])
            for k, v in brain.target.items():
                setattr(brain, k, v)
            for _ in range(1200):
                g = Game(make_deck=lambda: rnd.sample(DECK, 52))
                players = [g.join(f'P{i}', True) for i in range(6)]
                players[3].chips = chips                     # 第一局 P0 是庄家，P3 最先行动
                g.start_hand()
                brain.hand_no, brain.bored = -1, bored
                count += decide(g.bot_view(g.turn), brain, rnd)[0] != 'fold'
            return count / 1200
        base = entered(2000, 0)
        self.assertGreater(entered(6000, 0), base * 1.15)
        self.assertGreater(entered(2000, 9), base * 1.25)

    def test_style_changes(self):
        rnd = random.Random(9)

        def seen(fold_rate):
            b, count, changes = Brain(rnd), {}, 0
            for _ in range(3000):
                old = b.style
                b.after_hand(0, 20, False, rnd, fold_rate)
                changes += b.style != old
                count[b.style] = count.get(b.style, 0) + 1
            return b, count, changes
        _, nits, changes = seen(0.7)
        _, callers, _ = seen(0.3)
        self.assertEqual(set(nits), set(STYLES))                # 每种打法都会出现
        self.assertTrue(200 < changes < 500)                     # 大约每 6~14 局换一次
        self.assertGreater(nits['激进'], callers['激进'])        # 对手爱弃牌就多施压
        self.assertGreater(callers['稳健'], nits['稳健'])
        b = Brain(rnd)
        b.switch(rnd, ['疯狂'], hands=99)
        for _ in range(12):
            b.after_hand(0, 20, False, rnd)
        self.assertAlmostEqual(b.loose, b.target['loose'], delta=0.01)       # 逐渐过渡到新打法


if __name__ == '__main__':
    unittest.main()
