"""不限时与共用设备测试：python3 -m unittest test_seats"""
import json, os, tempfile, unittest
os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
import queue, time
import server
from engine import GameError

class Seats(unittest.TestCase):
    def setUp(self):
        r = self.r = server.Room('ABCDE'); self.a = r.add('甲', None); r.host = self.a['id']; self.b = r.add('乙', None)
        r.handle(self.a, 'addlocal', dict(name='丙')); self.c = r.members[2]; self.on(self.a, self.b)
    def on(self, *ms): self.r.subs = [dict(q=queue.Queue(), mid=m['id'], t=time.time()) for m in ms]
    def start(self, turn):
        self.r.handle(self.a, 'start', {}); g = self.r.game; g.s['turn'] = self.r.idx(turn['id']); self.r.push(); return g
    def bad(self, m, a, **d):
        with self.assertRaises(GameError): self.r.handle(m, a, d)
    def test_no_timeout(self):
        g = self.start(self.b); far = time.time() + 86400; before = json.dumps(g.s)
        self.on(self.a); self.r.tick(far); self.assertEqual(json.dumps(g.s), before)          # 断线一整天也不会被代打
        g.s.update(phase='auction', auc=dict(t=1, bid=0, lead=-1, passed=[])); self.r.tick(far); self.assertEqual(g.s['phase'], 'auction')
        for m in (self.a, self.b): self.r.handle(m, 'pass', {})
        self.assertEqual(g.s['phase'], 'auction'); self.r.handle(self.a, 'pass', {'as': self.c['id']}); self.assertIsNone(g.s['auc'])
    def test_broke_players_pass_automatically(self):
        g = self.start(self.b); g.s.update(phase='auction', auc=dict(t=1, bid=0, lead=-1, passed=[])); i = self.r.idx(self.b['id'])
        for j in range(3):
            if j != i: g.P(j)['cash'] = 300
        self.r.handle(self.b, 'bid', dict(v=400)); self.assertEqual(g.s['pr'][1]['o'], i)
    def test_acts_only_for_own_seats(self):
        g = self.start(self.c); self.bad(self.b, 'roll', **{'as': self.c['id']}); self.bad(self.a, 'roll'); self.bad(self.a, 'roll', **{'as': self.b['id']})
        self.assertIsNone(self.c['key']); self.assertIsNone(self.r.by_secret('')); self.r.handle(self.a, 'roll', {'as': self.c['id']}); self.assertTrue(g.s['dice_log'])
        self.assertIn(self.c['id'], self.r.online())
    def test_substitute(self):
        g = self.start(self.b); P = lambda m: g.P(self.r.idx(m['id'])); self.bad(self.a, 'sub', id=self.b['id'])
        self.on(self.a); self.r.handle(self.a, 'sub', dict(id=self.b['id'])); self.assertTrue(P(self.b)['auto'])
        n = len(g.s['dice_log']); self.r.tick(time.time() + 60); self.assertGreater(len(g.s['dice_log']), n)
        self.r.handle(self.b, 'back', {}); self.assertFalse(P(self.b)['auto'])
        self.r.handle(self.a, 'leave', {}); self.assertTrue(P(self.a)['auto'] and P(self.c)['auto'])
        self.r.handle(self.a, 'back', {}); self.assertFalse(P(self.a)['auto'] or P(self.c)['auto'])
        self.r.handle(self.a, 'sub', dict(id=self.c['id'])); self.r.handle(self.a, 'back', {}); self.assertTrue(P(self.c)['auto'])
    def test_host_can_force_after_waiting(self):
        g = self.start(self.b); k = self.b['id']; P = lambda: g.P(self.r.idx(k)); self.assertEqual(list(self.r.since), [k])
        self.bad(self.a, 'sub', id=k); self.r.since[k] -= server.FORCE + 1; self.r.push()
        d = self.r.add('丁', None); self.on(self.a, self.b, d); self.bad(d, 'sub', id=k)       # 只有房主可以
        self.r.handle(self.b, 'chat', dict(t='hi')); self.r.handle(self.a, 'sub', dict(id=k)); self.assertTrue(P()['auto']); self.assertNotIn(k, self.r.since)
        t = time.time() + 60
        while g.s['turn'] == self.r.idx(k) and t < time.time() + 6000: self.r.tick(t); t += 60
        self.assertNotEqual(g.s['turn'], self.r.idx(k))
        self.r.handle(self.b, 'back', {}); self.assertFalse(P()['auto'])
    def test_acting_restarts_the_clock(self):
        g = self.start(self.b); k = self.b['id']; self.r.since[k] -= server.FORCE + 1; g.s['pr'][1]['o'] = self.r.idx(k)
        self.r.handle(self.b, 'mort', dict(t=1)); self.bad(self.a, 'sub', id=k)
    def test_heartbeat(self):
        self.assertIn(self.b['id'], self.r.online())
        for s in self.r.subs: s['t'] -= server.STALE + 1
        self.assertEqual(self.r.online(), set()); self.r.seen[self.a['id']] = time.time(); self.assertEqual(self.r.online(), {self.a['id'], self.c['id']})
    def test_lobby(self):
        self.bad(self.b, 'kick', id=self.c['id']); self.r.handle(self.b, 'addlocal', dict(name='丁')); d = self.r.members[3]
        self.r.handle(self.b, 'kick', dict(id=d['id'])); self.assertEqual(len(self.r.members), 3)
        r = server.Room.load(json.loads(json.dumps(self.r.dump()))); self.assertEqual(r.members[2]['own'], self.a['id'])
        self.r.handle(self.a, 'leave', {}); self.assertEqual(self.r.members, [self.b]); self.assertEqual(self.r.host, self.b['id'])

if __name__ == '__main__': unittest.main()
