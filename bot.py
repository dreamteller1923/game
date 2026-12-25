"""电脑玩家：只看公开信息，只通过 Game.act 行动，规则与真人完全相同。"""
from engine import BOARD, GROUPS, GameError

def worth(g, own):
    v = 0
    for gr, ts in GROUPS.items():
        mine = [t for t in ts if t in own]
        if not mine: continue
        base = sum(BOARD[t]['price'] * (0.55 if g.s['pr'][t]['m'] else 1) for t in mine)
        if gr == 'R': v += base + [0, 0, 50, 150, 300][len(mine)]
        elif gr == 'U': v += base + (60 if len(mine) == 2 else 0)
        elif len(mine) == len(ts): v += base + 1.2 * sum(BOARD[t]['price'] for t in ts)
        else: v += base + (0.2 * base if len(mine) == len(ts)-1 else 0)
    return v

def tile_value(g, i, t):
    own = set(g.owned(i)); v = worth(g, own | {t}) - worth(g, own)
    for j in g.alive():            # 阻止别人集齐也有价值
        if j != i and all(x == t or g.s['pr'][x]['o'] == j for x in GROUPS[BOARD[t]['g']]): v += 0.4 * BOARD[t]['price']
    return v

def reserve(g): return min(250, 60 + 8 * g.s['round'])

def gains(g, x):
    f, to, give, get, c = x['f'], x['to'], set(x['give']), set(x['get']), x['cash']
    a, b = set(g.owned(f)), set(g.owned(to))
    return worth(g, a - give | get) - worth(g, a) - c, worth(g, b - get | give) - worth(g, b) + c

def ok(mine, other): return mine - 0.35 * max(0, other) > 15

def find_trade(g, i):
    s = g.s; own = set(g.owned(i)); cash = g.P(i)['cash']
    free = lambda t: not (BOARD[t]['k'] == 'street' and any(s['pr'][x]['h'] for x in GROUPS[BOARD[t]['g']]))
    for gr, ts in GROUPS.items():
        miss = [t for t in ts if t not in own]
        if gr in 'RU' or len(miss) != 1 or s['pr'][miss[0]]['o'] < 0: continue
        t = miss[0]; o = s['pr'][t]['o']; key = f'{i}-{t}'
        if s['round'] < s['nag'].get(key, 0): continue
        for q in [None] + sorted((q for q in own if BOARD[q]['g'] != gr and free(q)), key=lambda q: -tile_value(g, o, q))[:4]:
            x = dict(f=i, to=o, give=[] if q is None else [q], get=[t], cash=0)
            me, you = gains(g, x)      # 求让对方刚好愿意的现金
            c = int((15 + 0.35*me - you) / 1.35 / 10 + 2) * 10
            c = max(c, -max(0, g.P(o)['cash'] - 150))
            if c > cash - 80: continue
            if ok(me - c, you + c) and ok(you + c, me - c): return key, dict(to=o, give=x['give'], get=x['get'], cash=c)
    return None

def raise_cash(g, i, now):
    own = g.owned(i)
    for a in ('mort', 'sell'):
        c = [t for t in own if not g.can(i, a, t)]
        if a == 'mort': c.sort(key=lambda t: (g.full(i, BOARD[t]['g']), BOARD[t]['price']))
        else: c.sort(key=lambda t: BOARD[t]['cost'])
        if c: return g.act(i, a, dict(t=c[0]), now)
    return g.act(i, 'bust', None, now)

def step(g, i, now):
    """替玩家 i 做一步（轮到其决策时调用）。"""
    s = g.s; p = g.P(i); ph = s['phase']
    if s['trade']:
        x = s['trade']; f, t = gains(g, x)
        return g.act(i, 'accept' if ok(t, f) and p['cash'] + x['cash'] >= 60 else 'reject', None, now)
    if ph == 'auction':
        x = s['auc']; cap = min(tile_value(g, i, x['t']), p['cash'] - 40)
        inc = 10 if x['bid'] < 100 else 20
        return g.act(i, 'bid', dict(v=x['bid']+inc), now) if x['bid'] + inc <= cap else g.act(i, 'pass', None, now)
    if ph == 'debt': return raise_cash(g, i, now)
    if ph == 'buy':
        b = BOARD[s['buy']]; left = p['cash'] - b['price']
        good = tile_value(g, i, s['buy']) > 1.15 * b['price']
        return g.act(i, 'buy' if left >= (0 if good else min(100, reserve(g))) else 'skip', None, now)
    if ph == 'roll' and p['jail']:
        early = any(r and r['o'] < 0 for r in s['pr']) and s['round'] < 20
        if early and p['cards']: return g.act(i, 'usecard', None, now)
        if early and p['cash'] > 250: return g.act(i, 'bail', None, now)
    if ph in ('roll', 'end'):
        c = [t for t in g.owned(i) if BOARD[t]['k'] == 'street' and not g.can(i, 'build', t) and p['cash'] - BOARD[t]['cost'] >= reserve(g)]
        if c:
            return g.act(i, 'build', dict(t=max(c, key=lambda t: (BOARD[t]['rent'][s['pr'][t]['h']+1] - BOARD[t]['rent'][s['pr'][t]['h']]) / BOARD[t]['cost'])), now)
        c = [t for t in g.owned(i) if s['pr'][t]['m'] and p['cash'] - BOARD[t]['price']*0.55 >= reserve(g) + 100]
        if c: return g.act(i, 'unmort', dict(t=max(c, key=lambda t: g.full(i, BOARD[t]['g']))), now)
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
