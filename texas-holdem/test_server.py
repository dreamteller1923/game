import http.client
import json
import threading
import time
import unittest

import server

CONFIG = {'sb': 10, 'bb': 20, 'stack': 2000, 'seconds': 30}


class ServerTest(unittest.TestCase):
    def start(self, password=''):
        self.table = server.Table(password)
        srv = server.Server(('127.0.0.1', 0), self.table)
        self.port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

    def request(self, method, path, body=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        self.addCleanup(c.close)
        c.request(method, path, body)
        return c.getresponse()

    def api(self, kind, **data):
        r = self.request('POST', '/api', json.dumps({'type': kind, **data}))
        return r.status, json.loads(r.read())

    def events(self, token='', credential=''):
        r = self.request('GET', f'/events?token={token}&pass={credential}')
        return r, json.loads(r.readline()[6:])

    def test_pages_and_bad_requests(self):
        self.start()
        self.assertIn('德州扑克', self.request('GET', '/').read().decode())
        self.assertEqual(self.request('GET', '/health').read(), b'ok')
        self.assertEqual(self.request('GET', '/server.py').status, 404)
        for body in ('', 'x', 'null', '[1]', '[' * 3000, '{"type":"act"}', '{"type":"join","token":[],"name":""}', 'x' * 5000):
            self.assertEqual(self.request('POST', '/api', body).status, 400, body[:20])

    def test_password(self):
        self.start('abc德州123')
        self.assertEqual(self.events()[1], {'locked': True})
        self.assertEqual(self.api('join', name='A')[0], 400)
        self.assertEqual(self.api('join', name='A', **{'pass': 'é' * 64})[0], 400)
        self.assertEqual(self.api('login', password='wrong')[1], {'error': '房间密码不对'})
        credential = self.api('login', password='abc德州123')[1]['pass']
        self.assertEqual(self.api('join', name='A', **{'pass': credential})[0], 200)
        self.assertEqual(self.events(credential=credential)[1]['phase'], 'idle')
        for _ in range(20):
            last = self.api('login', password='wrong')
        self.assertIn('次数过多', last[1]['error'])

    def test_join_play_and_disconnect(self):
        self.start()
        a, b = (self.api('join', name=n)[1]['token'] for n in 'AB')
        self.assertEqual(self.api('join', name='A')[0], 400)
        ra, _ = self.events(a)
        rb, view = self.events(b)
        self.assertEqual([p['connected'] for p in view['players']], [True, True])
        self.assertEqual(self.api('run', token=b, on=True)[1], {'error': '只有房主可以操作'})
        self.assertEqual(self.api('run', token=a, on=True)[1], {'error': '请先完成牌桌设置'})
        self.assertEqual(self.api('config', token=a, config=CONFIG)[0], 200)
        self.assertEqual(self.api('run', token=a, on=True)[0], 200)
        with self.table.lock:
            self.table.tick()
            self.table.idle_since -= 5
            self.table.tick()
            g = self.table.game
            self.assertEqual(g.phase, 'preflop')
            turn = a if self.table.player(a).id == g.turn else b
        self.assertEqual(self.api('act', token=turn, action='call', seq=-1)[1], {'error': '局面已变化，请重新操作'})
        self.assertEqual(self.api('act', token=turn, action='call', seq=g.seq)[0], 200)
        rb.close()
        deadline = time.time() + 4
        while self.table.player(b).connected and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(self.table.player(b).connected)

    def test_bot_gives_up_seat(self):
        t = server.Table()
        token = t.handle({'type': 'join', 'name': '人'})['token']
        t.connect(token)
        for _ in range(8):
            t.handle({'type': 'addBot', 'token': token})
        with self.assertRaises(server.GameError):
            t.handle({'type': 'addBot', 'token': token})
        t.handle({'type': 'join', 'name': '朋友'})
        self.assertEqual((len(t.game.players), sum(p.bot for p in t.game.players)), (9, 7))

    def test_broke_bot_rebuys_and_game_stops_without_humans(self):
        t = server.Table()
        token = t.handle({'type': 'join', 'name': '人'})['token']
        client = t.connect(token)
        t.handle({'type': 'addBot', 'token': token})
        t.handle({'type': 'config', 'token': token, 'config': CONFIG})
        t.handle({'type': 'run', 'token': token, 'on': True})
        human, bot = t.game.players

        def next_hand():
            t.tick()
            if t.idle_since is not None:
                t.idle_since -= 5
            t.tick()
            return t.game.phase
        bot.chips = 0                                    # 一对一时电脑输光，也要能继续
        self.assertEqual(next_hand(), 'preflop')
        self.assertEqual((bot.buy_in, bot.chips + bot.total), (4000, 2000))
        t.disconnect(client)                             # 真人离线：打完当前一局就停
        for _ in range(100):
            t.deadline = t.bot_at = 0
            t.tick()
            if t.game.phase == 'idle':
                break
        self.assertEqual((next_hand(), t.game.hand_no), ('idle', 1))
        t.connect(token)
        self.assertEqual((next_hand(), t.game.hand_no), ('preflop', 2))

    def test_host_ends_table(self):
        for scope, names, chips, configured in (('bots', ['房主', '朋友'], 1500, True), ('all', ['房主'], 2000, False)):
            t = server.Table()
            tokens = [t.handle({'type': 'join', 'name': n})['token'] for n in ('房主', '朋友')]
            for token in tokens:
                t.connect(token)
            for _ in range(3):
                t.handle({'type': 'addBot', 'token': tokens[0]})
            t.handle({'type': 'config', 'token': tokens[0], 'config': CONFIG})
            t.handle({'type': 'run', 'token': tokens[0], 'on': True})
            g = t.game
            for p in g.players:
                p.chips = 1500
            g.start_hand()
            g.act(g.turn, 'raise', 100)
            t.broadcast()
            with self.assertRaises(server.GameError):
                t.handle({'type': 'end', 'token': tokens[1], 'scope': scope})
            t.handle({'type': 'end', 'token': tokens[0], 'scope': scope})
            t.broadcast()
            self.assertEqual([p.name for p in g.players], names)
            self.assertEqual([p.chips for p in g.players], [chips] * len(names))      # 已下的注退回
            self.assertEqual((g.phase, g.pot(), t.running, t.configured, len(t.brains)), ('idle', 0, False, configured, 0))
            self.assertEqual(t.player(tokens[1]) is None, scope == 'all')
            for _ in range(3):
                t.tick()
            self.assertEqual(g.phase, 'idle')

    def test_end_after_showdown_keeps_winnings(self):
        t = server.Table()
        token = t.handle({'type': 'join', 'name': '房主'})['token']
        t.connect(token)
        t.handle({'type': 'addBot', 'token': token})
        g = t.game
        g.start_hand()
        g.act(g.turn, 'fold')
        chips = g.players[0].chips
        t.handle({'type': 'end', 'token': token, 'scope': 'bots'})
        self.assertEqual(g.players[0].chips, chips)


if __name__ == '__main__':
    unittest.main()
