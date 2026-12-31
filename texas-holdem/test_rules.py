import json
import random
import re
import unittest
from pathlib import Path
from unittest import mock

import engine
from engine import DECK, Game, GameError, evaluate, strength


def setup(stacks, deck=None):
    g = Game(**({'make_deck': lambda: deck.split()[::-1]} if deck else {}))
    players = [g.join(f'P{i}') for i in range(len(stacks))]
    for p, chips in zip(players, stacks):
        p.chips = chips
    return (g, *players)


class Rules(unittest.TestCase):
    def test_hands(self):
        order = [
            ('As Kd 9h 7c 5s 3d 2h', '高牌'), ('As Ad 9h 7c 5s 3d 2h', '一对'), ('As Ad 9h 9c 5s 5d 2h', '两对'),
            ('As Ad Ah 9c 5s 3d 2h', '三条'), ('As 2d 3h 4c 5s Kd Kh', '顺子'), ('2d 3h 4c 5s 6s Kd Kh', '顺子'),
            ('As 9s 7s 3s 2s Ad Ah', '同花'), ('As Ad Ah 9c 9s 9d 2h', '葫芦'), ('2s 2d 2h 2c As Ad Ah', '四条'),
            ('As 2s 3s 4s 5s 6d 7h', '同花顺'), ('As Ks Qs Js Ts 9s 8s', '皇家同花顺')]
        prev = -1
        for cards, name in order:
            h = evaluate(cards.split())
            self.assertEqual(h['name'], name, cards)
            self.assertGreater(h['value'], prev, cards)
            self.assertEqual(len(h['cards']), 5)
            prev = h['value']
        value = lambda s: evaluate(s.split())['value']
        self.assertEqual(value('As Kd Qh Jc Ts 2d 3h'), value('Ad Ks Qh Jc Ts 4d 5h'))
        self.assertGreater(value('As Ad Kh 7c 5s'), value('Ah Ac Qh 7c 5s'))

    def test_heads_up_blinds(self):
        g, a, b = setup([1000, 1000])
        g.start_hand()
        self.assertEqual((g.button, a.bet, b.bet, g.turn), (a.seat, 10, 20, a.id))
        g.act(a.id, 'call')
        self.assertEqual(g.turn, b.id)
        self.assertTrue(g.legal(b.id)['canRaise'])       # 大盲仍有加注权
        g.act(b.id, 'check')
        g.advance()
        self.assertEqual((len(g.board), g.turn), (3, b.id))

    def test_side_pots(self):
        # 庄 P0；发牌顺序 P1 P2 P0。P1=AA（短） P2=KK P0=QQ
        g, p0, p1, p2 = setup([1000, 100, 500], 'As Ks Qs Ad Kd Qd 2c 3c 7h 8d 4c 9s 5c Jh')
        g.start_hand()
        g.act(p0.id, 'raise', 1000)
        g.act(p1.id, 'call')
        g.act(p2.id, 'call')
        self.assertEqual(p0.chips, 500)                  # 多出的 500 无人跟，退回
        while g.wait == 'street':
            g.advance()
        self.assertEqual((p0.chips, p1.chips, p2.chips), (500, 300, 800))

    def test_short_all_in_does_not_reopen(self):
        g, p0, p1, p2 = setup([1000, 150, 1000])
        g.start_hand()
        g.act(p0.id, 'raise', 100)
        for bad in (120, 150.0, True, None, '150'):
            with self.assertRaises(GameError):
                g.act(p1.id, 'raise', bad)
        g.act(p1.id, 'raise', 150)
        self.assertEqual((g.legal(p2.id)['canRaise'], g.legal(p2.id)['minTo']), (True, 230))
        g.act(p2.id, 'call')
        self.assertEqual((g.turn, g.legal(p0.id)['canRaise']), (p0.id, False))

    def test_shows_chips_put_in_this_time(self):
        g, p0, p1, p2 = setup([1000, 1000, 300])
        g.start_hand()
        g.act(p0.id, 'raise', 60)
        self.assertEqual(p0.last, '加注 60')
        g.act(p1.id, 'raise', 150)                       # 小盲已下 10，这次拿出 140
        self.assertEqual((p1.last, p1.bet), ('加注 140', 150))
        g.act(p2.id, 'call')
        self.assertEqual(p2.last, '跟注 130')
        g.act(p0.id, 'raise', 400)
        g.act(p1.id, 'fold')
        g.act(p2.id, 'call')
        self.assertEqual(p2.last, '全下 150')

    def test_log_records_shown_hands(self):
        logs = []
        g, p0, p1 = setup([1000, 1000], 'As Kh Ad Qh 2c Ac 7d Kd 3c 7s 4c 9h')
        g.log = logs.append
        g.start_hand()                                   # 先发给 P1：AA，P0：KQ
        g.act(p0.id, 'raise', 1000)
        g.act(p1.id, 'call')
        while g.wait == 'street':
            g.advance()
        self.assertEqual(logs[-3:], ['P1 亮牌 ♠A ♦A，葫芦（♠A ♦A ♣A ♦7 ♠7）', 'P0 亮牌 ♥K ♥Q，两对（♥K ♦K ♦7 ♠7 ♣A）', 'P1 赢得 2000（葫芦）'])

    def test_log_records_voluntary_show(self):
        logs = []
        g, p0, p1 = setup([1000, 1000], 'As Kh Ad Qh 2c Ac 7d Kd 3c 7s 4c 9h')
        g.log = logs.append
        g.start_hand()
        g.act(p0.id, 'fold')
        self.assertFalse(any('亮牌' in x for x in logs))  # 没有展示就不泄露
        g.show(p1.id)
        g.show(p1.id)
        self.assertEqual([x for x in logs if '亮牌' in x], ['P1 亮牌 ♠A ♦A'])

    def test_drama_mode(self):
        rnd = random.Random(5)
        shuffled = lambda: rnd.sample(DECK, 52)
        for n in (2, 6):
            def play(make):
                """真正发牌打到河牌，返回 (顺子以上的比例, 各座位获胜次数)"""
                big, wins = 0, [0] * n
                for _ in range(1500):
                    g, *players = setup([1000] * n)
                    g.make_deck = shuffled
                    g.config['drama'] = make
                    g.start_hand()
                    assert len(set(g.deck + [c for p in players for c in p.hole])) == 52
                    while g.wait != 'hand':
                        if g.wait:
                            g.advance()
                        else:
                            g.act(g.turn, 'check' if g.legal(g.turn)['canCheck'] else 'call')
                    values = [strength(p.hole + g.board) for p in players]
                    big += sum(v // 15 ** 5 >= 4 for v in values)
                    for i, v in enumerate(values):
                        wins[i] += v == max(values)
                return big / 1500 / n, wins
            with mock.patch.object(engine, 'DRAMA_CHANCE', 1):
                normal, drama = play(False), play(True)
            self.assertGreater(drama[0], normal[0] * 2.5)
            self.assertLess(max(drama[1]) / min(drama[1]), 1.35)       # 不偏向任何座位

    def test_drama_only_in_random_hands(self):
        with mock.patch.object(engine, 'dramatic_deck', wraps=engine.dramatic_deck) as spy:
            for drama, low, high in ((False, 0, 0), (True, 120, 240)):
                g, *_ = setup([1000, 1000])
                g.config['drama'] = drama
                for _ in range(900):
                    g.start_hand()
                    g.act(g.turn, 'fold')
                    g.advance()
                self.assertTrue(low <= spy.call_count <= high, spy.call_count)
            self.assertNotIn('drama', {k for k in g.view(g.players[0].id) if k != 'config'})

    def test_drama_config(self):
        g, *_ = setup([1000, 1000])
        self.assertFalse(g.config['drama'])
        base = {'sb': 10, 'bb': 20, 'stack': 2000, 'seconds': 30}
        g.set_config({**base, 'drama': True})
        self.assertIs(g.config['drama'], True)
        g.set_config(base)
        self.assertIs(g.config['drama'], False)

    def squid_game(self, n, chips=2000):
        g, *players = setup([chips] * n)
        g.config['squid'] = True
        return g, players

    def win(self, g, winner):
        """让 winner 赢下一局（其他人都弃牌）。"""
        g.start_hand()
        while g.wait != 'hand':
            p = g.get(g.turn)
            g.act(p.id, 'fold' if p is not winner else 'check' if g.legal(p.id)['canCheck'] else 'call')

    def test_squid_scale(self):
        self.assertEqual([engine.squid_worth(k) for k in range(6)], [0, 1, 3, 7, 11, 15])

    def test_squid_round(self):
        g, (a, b, c, d) = self.squid_game(4)
        self.win(g, a)
        self.assertEqual((g.view(a.id)['squid'], g.result['squid']), ({'unit': 60, 'left': 2, 'total': 3}, {'winner': 'P0', 'settle': None}))
        g.advance()
        self.win(g, a)
        g.advance()
        late = g.join('晚到')                             # 中途入座，本轮不参加
        self.win(g, late)
        self.assertIsNone(g.result['squid']['winner'])
        self.assertIsNone(next(p for p in g.view(a.id)['players'] if p['id'] == late.id)['squids'])
        g.advance()
        g.start_hand()
        while g.wait != 'hand':
            p = g.get(g.turn)
            g.act(p.id, 'fold' if p is not b else 'check' if g.legal(p.id)['canCheck'] else 'call')
        # a 两只值 3 份，b 一只值 1 份：c、d 各赔 4 份
        self.assertEqual(g.result['squid']['settle'], [{'name': 'P2', 'paid': 240}, {'name': 'P3', 'paid': 240}])
        self.assertEqual(sum(p.chips for p in g.players), 2000 * 5)
        self.assertEqual(g.view(a.id)['squid']['left'], 0)
        g.advance()
        g.start_hand()
        self.assertEqual((g.view(a.id)['squid']['total'], set(g.squid['counts'].values())), (4, {0}))

    def test_squid_payment_split_and_shortage(self):
        g, (a, b, c, d) = self.squid_game(4)
        g.squid = {'unit': 40, 'counts': {a.id: 2, b.id: 1, c.id: 0, d.id: 0}, 'done': False}
        c.chips = 101
        d.chips = 0
        g.squid_settle()
        self.assertEqual([a.chips, b.chips, c.chips, d.chips], [2075, 2026, 0, 0])

    def test_squid_leaver_and_split_pot(self):
        g, (a, b, c) = self.squid_game(3)
        self.win(g, a)
        g.advance()
        g.leave(c.id)                                    # 只剩两人，本轮鱿鱼已够，开局前结算
        g.start_hand()
        self.assertEqual((a.chips + a.total) - (b.chips + b.total) >= 120, True)
        self.assertEqual(g.squid['counts'], {a.id: 0, b.id: 0})
        g, p0, p1 = setup([1000, 1000], '2s 2h 3d 3c 5h Ac Kd Qd 9c Js 4c Ts')
        g.config['squid'] = True
        g.start_hand()
        g.act(p0.id, 'raise', 1000)
        g.act(p1.id, 'call')
        while g.wait == 'street':
            g.advance()
        self.assertEqual(len(g.result['winners']), 2)
        self.assertEqual((g.result['squid'], g.squid_left()), ({'winner': None, 'settle': None}, 1))

    def test_squid_fine_is_fixed(self):
        g, (a, b) = self.squid_game(2)
        base = {'sb': 10, 'bb': 20, 'stack': 2000, 'seconds': 30, 'squid': True}
        g.set_config(base)
        self.assertEqual(g.config['fine'], 60)
        for bad in (0, -5, 'x', 1.5, None):
            self.assertRaises(GameError, g.set_config, {**base, 'fine': bad})
        g.set_config({**base, 'fine': 150})
        b.chips = 50000                                  # 筹码再多，罚金也不变
        self.win(g, a)
        self.assertEqual(g.result['squid']['settle'], [{'name': 'P1', 'paid': 150}])

    def test_squid_off_and_value(self):
        g, (a, b, c) = self.squid_game(3)
        g.start_hand()
        # 剩 2 只、三人都没有：stay = 2/3，多收 2 份，免赔 2.5 份
        self.assertEqual(g.bot_view(a.id)['squidValue'], round(60 * (2 / 3) * 4.5))
        g.abort()
        g.set_config({'sb': 10, 'bb': 20, 'stack': 2000, 'seconds': 30})
        self.assertIsNone(g.view(a.id)['squid'])
        g.start_hand()
        self.assertEqual((g.bot_view(a.id)['squidValue'], g.squid), (0, None))

    def test_rules_page_examples(self):
        """规则说明里的例牌与引擎的牌型、排序一致。"""
        page = (Path(__file__).parent / 'index.html').read_text(encoding='utf-8')
        rows = re.findall(r"^  \['(\S+)', '.*?', '[\d.]+%', '([^']+)', \d\],$", page, re.M)
        self.assertEqual([name for name, _ in rows], engine.HAND_NAMES[::-1])
        hands = [evaluate(cards.split()) for _, cards in rows]
        self.assertEqual([h['name'] for h in hands], [name for name, _ in rows])
        self.assertEqual(hands, sorted(hands, key=lambda h: -h['value']))

    def test_everyone_folds(self):
        g, p0, p1, p2 = setup([1000] * 3)
        g.start_hand()
        g.act(p0.id, 'fold')
        g.act(p1.id, 'fold')
        self.assertEqual((p2.chips, g.result['showdown']), (1010, False))
        self.assertEqual(g.view(p0.id)['players'][2]['hole'], ['', ''])

    def test_hidden_cards(self):
        g, a, b = setup([1000, 1000])
        g.start_hand()
        for viewer in (g.view(a.id), g.bot_view(a.id)):
            text = json.dumps(viewer)
            self.assertTrue(all(f'"{c}"' in text for c in a.hole))
            self.assertFalse(any(f'"{c}"' in text for c in b.hole))
        self.assertFalse(any(f'"{c}"' in json.dumps(g.view(None)) for c in a.hole + b.hole))

    def test_folded_player_still_sees_own_hand(self):
        g, p0, p1, p2 = setup([1000] * 3, 'As Ks 9s Ad Kd 9d 2c 9h 7h 8d 4c 9c 5c Jh')
        g.start_hand()
        for p, action in ((p0, 'call'), (p1, 'call'), (p2, 'check')):
            g.act(p.id, action)
        g.advance()
        g.act(p1.id, 'check')
        g.act(p2.id, 'check')
        g.act(p0.id, 'raise', 20)
        g.act(p1.id, 'fold')
        self.assertEqual(g.view(p1.id)['myHand'], '一对')
        self.assertEqual(g.view(p2.id)['players'][1]['hole'], ['', ''])      # 别人仍看不到
        self.assertIsNone(g.view(None)['myHand'])
        g.act(p2.id, 'call')
        g.advance()
        self.assertEqual((len(g.board), g.view(p1.id)['myHand']), (4, '两对'))

    def test_random_games(self):
        """随机对局：筹码守恒且不会卡死。"""
        rnd = random.Random(5)
        for _ in range(300):
            g, *_ = setup([rnd.randint(1, 1500) for _ in range(rnd.randint(2, 9))])
            total = lambda: sum(p.chips + p.total for p in g.players)
            start = total()
            for _ in range(15):
                if not g.start_hand():
                    break
                steps = 0
                while g.wait != 'hand':
                    steps += 1
                    self.assertLess(steps, 500, '牌局卡死')
                    if g.wait:
                        g.advance()
                        continue
                    rules, r = g.legal(g.turn), rnd.randrange(10)
                    if rnd.randrange(60) == 0:
                        g.leave(rnd.choice(g.players).id)
                    elif rules['canRaise'] and r < 3:
                        g.act(g.turn, 'raise', rnd.randint(rules['minTo'], rules['maxTo']) if r else rules['minTo'])
                    elif r == 3:
                        g.act(g.turn, 'fold')
                    else:
                        g.act(g.turn, 'check' if rules['canCheck'] else 'call')
                    self.assertEqual(total(), start)
                    self.assertTrue(all(p.chips >= 0 for p in g.players))
                if any(p.leaving for p in g.players):
                    break                                # 离开者会带走筹码，不再核对
                g.advance()


if __name__ == '__main__':
    unittest.main()
