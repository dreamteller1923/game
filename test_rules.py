"""规则单元测试：python3 -m unittest test_rules"""
import json, unittest
import engine
from engine import MAPS, Game, GameError, pick_map

def new(n=6, **k): return Game.new([dict(id=str(i), name=f'P{i}') for i in range(n)], 60, 1, 0, 'seed', **k)
def at(g, name): return next(t for t, b in enumerate(g.B) if b['n'] == name)
def debt(g, i, to, amt):
    g.s.update(turn=i, phase='roll', debts=[dict(p=i, to=to, amt=amt, why='测试')]); g._settle(0)

class Rules(unittest.TestCase):
    def test_maps(self):
        for m, size in (('std', 40), ('big', 52)):
            b = MAPS[m]['board']; self.assertEqual(len(b), size); q = size // 4
            self.assertEqual([b[i * q]['k'] for i in range(4)], ['go', 'jail', 'park', 'gojail'])
            names = {t['n'] for t in b}
            for _, k, v in engine.CHANCE + engine.CHEST:
                if k == 'goto': self.assertIn(v, names)
                if k == 'back': self.assertEqual(v, 3)
        self.assertEqual([pick_map('auto', n) for n in range(2, 7)], ['std', 'std', 'big', 'big', 'big'])
        self.assertEqual(new(6, map='std').s['map'], 'std')
    def test_restart_then_out(self):
        g = new(3); t = at(g, '开罗'); g.s['pr'][t]['o'] = 0; g.P(0)['cash'] = 1000; c = g.P(1)['cash']
        debt(g, 0, 1, 99999); self.assertEqual(g.s['phase'], 'debt'); g.act(0, 'bust')
        self.assertEqual(g.P(1)['cash'], c + 1300)                # 只拿到现金 1000 + 抵押价 300
        self.assertEqual(g.s['pr'][t]['o'], -1)                   # 地产重新开放，不归债主
        self.assertEqual((g.P(0)['cash'], g.P(0)['out'], g.P(0)['re']), (engine.RESTART, False, 0))
        debt(g, 0, 1, 99999); g.act(0, 'bust'); self.assertTrue(g.P(0)['out']); self.assertEqual(g.P(0)['rank'], 3)
    def test_cannot_bust_when_solvent(self):
        g = new(3); g.s['pr'][at(g, '纽约')]['o'] = 0; g.P(0)['cash'] = 0; debt(g, 0, 1, 1500)
        with self.assertRaises(GameError): g.act(0, 'bust')
    def test_group_cards_do_not_scale_with_players(self):
        for n in (2, 4, 6):
            for v in (600, -750):
                g = new(n); i = next(k for k, c in enumerate(engine.CHEST if v > 0 else engine.CHANCE) if c[1] == 'each')
                kind = 'chest' if v > 0 else 'chance'; g.s[kind] = [i]; c = g.P(0)['cash']; total = sum(p['cash'] for p in g.s['ps'])
                g._card(0, kind, 0); g._settle(0)
                self.assertEqual(g.P(0)['cash'] - c, v); self.assertEqual(sum(p['cash'] for p in g.s['ps']), total)
    def test_weak(self):
        g = new(6); g.s['round'] = 4
        for i, c in enumerate([100, 200, 2000, 2000, 2000, 2000]): g.P(i)['cash'] = c
        self.assertEqual(g.weak(), [0, 1]); g.P(5)['out'] = g.P(4)['out'] = True; self.assertEqual(g.weak(), [0])
        g.P(1)['cash'] = 100; self.assertEqual(g.weak(), [])      # 并列不偏袒
    def test_util_and_gift(self):
        g = new(6); u = [at(g, x) for x in ('电网', '水务', '通信')]
        for k, t in enumerate(u): g.s['pr'][t]['o'] = 0; self.assertEqual(g.rent(t, 7), 7 * [40, 100, 160][k])
        c = [p['cash'] for p in g.s['ps']]; g.P(2)['pos'] = at(g, '红包雨'); g._land(2, 0)
        self.assertEqual([p['cash'] - x for p, x in zip(g.s['ps'], c)], [200, 200, 1000, 200, 200, 200])
    def test_old_save(self):
        s = json.loads(json.dumps(new(3).s)); del s['map'], s['x10']; s['ps'][0]['cash'] = 1500; s['pool'] = 30
        for p in s['ps']: del p['re']
        g = Game(s); self.assertEqual(len(g.B), 40); self.assertIn('ps', g.view(0))
        self.assertEqual((g.P(0)['cash'], g.s['pool']), (15000, 300))       # 旧金额 ×10，且只换算一次
        self.assertEqual(Game(json.loads(json.dumps(g.s))).P(0)['cash'], 15000)
    def test_prices_are_hundreds(self):
        for m in MAPS.values():
            for t in m['board']:
                for k in ('price', 'cost', 'amt'): self.assertEqual(t.get(k, 0) % 100, 0)

if __name__ == '__main__': unittest.main()
