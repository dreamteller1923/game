"""电脑玩家：只看公开信息，只通过 Game.act 行动，规则与真人完全相同。"""
from engine import GameError

def worth(g, own):
    v = 0
    for gr, ts in g.G.items():
        mine = [t for t in ts if t in own]
        if not mine: continue
        base = sum(g.B[t]['price'] * (0.55 if g.s['pr'][t]['m'] else 1) for t in mine)
        if gr == 'R': v += base + [0, 0, 500, 1500, 3000][len(mine)]
        elif gr == 'U': v += base + [0, 0, 600, 1600][len(mine)]
        elif len(mine) == len(ts): v += base + 1.2 * sum(g.B[t]['price'] for t in ts)
        else: v += base + (0.2 * base if len(mine) == len(ts)-1 else 0)
    return v

def tile_value(g, i, t):
    own = set(g.owned(i)); v = worth(g, own | {t}) - worth(g, own)
    for j in g.alive():            # 阻止别人集齐也有价值
        if j != i and all(x == t or g.s['pr'][x]['o'] == j for x in g.G[g.B[t]['g']]): v += 0.4 * g.B[t]['price']
    return v

def reserve(g): return min(2500, 600 + 80 * g.s['round'])

def gains(g, x):
    f, to, give, get, c = x['f'], x['to'], set(x['give']), set(x['get']), x['cash']
    a, b = set(g.owned(f)), set(g.owned(to))
    return worth(g, a - give | get) - worth(g, a) - c, worth(g, b - get | give) - worth(g, b) + c

def ok(mine, other): return mine - 0.35 * max(0, other) > 150

def find_trade(g, i):
    s = g.s; own = set(g.owned(i)); cash = g.P(i)['cash']
    free = lambda t: not (g.B[t]['k'] == 'street' and any(s['pr'][x]['h'] for x in g.G[g.B[t]['g']]))
    for gr, ts in g.G.items():
        miss = [t for t in ts if t not in own]
        if gr in 'RU' or len(miss) != 1 or s['pr'][miss[0]]['o'] < 0: continue
        t = miss[0]; o = s['pr'][t]['o']; key = f'{i}-{t}'
        if s['round'] < s['nag'].get(key, 0): continue
        for q in [None] + sorted((q for q in own if g.B[q]['g'] != gr and free(q)), key=lambda q: (-tile_value(g, o, q), q))[:4]:
            x = dict(f=i, to=o, give=[] if q is None else [q], get=[t], cash=0)
            me, you = gains(g, x)      # 求让对方刚好愿意的现金
            c = int((150 + 0.35*me - you) / 1.35 / 100 + 2) * 100
            c = max(c, -max(0, g.P(o)['cash'] - 1500))
            if c > cash - 800: continue
            if ok(me - c, you + c) and ok(you + c, me - c): return key, dict(to=o, give=x['give'], get=x['get'], cash=c)
    return None

def raise_cash(g, i, now):
    own = g.owned(i)
    for a in ('mort', 'sell'):
        c = [t for t in own if not g.can(i, a, t)]
        if a == 'mort': c.sort(key=lambda t: (g.full(i, g.B[t]['g']), g.B[t]['price']))
        else: c.sort(key=lambda t: g.B[t]['cost'])
        if c: return g.act(i, a, dict(t=c[0]), now)
    return g.act(i, 'bust', None, now)

def step(g, i, now):
    """替玩家 i 做一步（轮到其决策时调用）。"""
    s = g.s; p = g.P(i); ph = s['phase']
    if s['trade']:
        x = s['trade']; f, t = gains(g, x)
        return g.act(i, 'accept' if ok(t, f) and p['cash'] + x['cash'] >= 600 else 'reject', None, now)
    if ph == 'auction':
        x = s['auc']; cap = min(tile_value(g, i, x['t']), p['cash'] - 400)
        inc = 100 if x['bid'] < 1000 else 200
        return g.act(i, 'bid', dict(v=x['bid']+inc), now) if x['bid'] + inc <= cap else g.act(i, 'pass', None, now)
    if ph == 'debt': return raise_cash(g, i, now)
    if ph == 'buy':
        b = g.B[s['buy']]; left = p['cash'] - b['price']
        good = tile_value(g, i, s['buy']) > 1.15 * b['price']
        return g.act(i, 'buy' if left >= (0 if good else min(1000, reserve(g))) else 'skip', None, now)
    if ph == 'roll' and p['jail']:
        early = any(r and r['o'] < 0 for r in s['pr']) and s['round'] < 20
        if early and p['cards']: return g.act(i, 'usecard', None, now)
        if early and p['cash'] > 2500: return g.act(i, 'bail', None, now)
    if ph in ('roll', 'end'):
        c = [t for t in g.owned(i) if g.B[t]['k'] == 'street' and not g.can(i, 'build', t) and p['cash'] - g.B[t]['cost'] >= reserve(g)]
        if c:
            return g.act(i, 'build', dict(t=max(c, key=lambda t: (g.B[t]['rent'][s['pr'][t]['h']+1] - g.B[t]['rent'][s['pr'][t]['h']]) / g.B[t]['cost'])), now)
        c = [t for t in g.owned(i) if s['pr'][t]['m'] and p['cash'] - g.B[t]['price']*0.55 >= reserve(g) + 1000]
        if c: return g.act(i, 'unmort', dict(t=max(c, key=lambda t: g.full(i, g.B[t]['g']))), now)
    if ph == 'roll': return g.act(i, 'roll', None, now)
    if ph == 'end':
        if s['tn'] < 1:
            r = find_trade(g, i)
            if r:
                s['nag'][r[0]] = s['round'] + 6
                try: return g.act(i, 'trade', r[1], now)
                except GameError: pass
        return g.act(i, 'end', None, now)

def actor(g):
    """当前需要做决定的玩家；拍卖时返回 None（多人同时）。"""
    s = g.s
    if s['phase'] in ('over', 'auction'): return None
    return s['trade']['to'] if s['trade'] else s['turn']
