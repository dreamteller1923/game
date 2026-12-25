"""大富翁规则引擎：纯逻辑，状态是可 JSON 化的 dict，时间由外部传入（便于模拟）。"""
import hashlib, hmac, secrets

def _st(name, g, price, rents, cost):
    return dict(k='street', n=name, g=g, price=price, rent=rents, cost=cost)
def _rr(name): return dict(k='rail', n=name, g='R', price=200)
def _ut(name): return dict(k='util', n=name, g='U', price=150)

BOARD = [
 dict(k='go', n='起点'), _st('西宁','A',60,[2,10,30,90,160,250],50), dict(k='chest', n='命运'),
 _st('银川','A',60,[4,20,60,180,320,450],50), dict(k='tax', n='所得税', amt=200), _rr('北站'),
 _st('贵阳','B',100,[6,30,90,270,400,550],50), dict(k='chance', n='机会'),
 _st('南昌','B',100,[6,30,90,270,400,550],50), _st('昆明','B',120,[8,40,100,300,450,600],50),
 dict(k='jail', n='监狱'), _st('长春','C',140,[10,50,150,450,625,750],100), _ut('电网'),
 _st('沈阳','C',140,[10,50,150,450,625,750],100), _st('大连','C',160,[12,60,180,500,700,900],100), _rr('东站'),
 _st('济南','D',180,[14,70,200,550,750,950],100), dict(k='chest', n='命运'),
 _st('郑州','D',180,[14,70,200,550,750,950],100), _st('青岛','D',200,[16,80,220,600,800,1000],100),
 dict(k='park', n='公益站'), _st('长沙','E',220,[18,90,250,700,875,1050],150), dict(k='chance', n='机会'),
 _st('武汉','E',220,[18,90,250,700,875,1050],150), _st('西安','E',240,[20,100,300,750,925,1100],150), _rr('南站'),
 _st('重庆','F',260,[22,110,330,800,975,1150],150), _st('成都','F',260,[22,110,330,800,975,1150],150), _ut('水务'),
 _st('苏州','F',280,[24,120,360,850,1025,1200],150), dict(k='gojail', n='入狱'),
 _st('南京','G',300,[26,130,390,900,1100,1275],200), _st('杭州','G',300,[26,130,390,900,1100,1275],200),
 dict(k='chest', n='命运'), _st('深圳','G',320,[28,150,450,1000,1200,1400],200), _rr('西站'),
 dict(k='chance', n='机会'), _st('上海','H',350,[35,175,500,1100,1300,1500],200), dict(k='tax', n='奢侈税', amt=100),
 _st('北京','H',400,[50,200,600,1400,1700,2000],200),
]
GROUPS = {}
for _i, _t in enumerate(BOARD):
    if 'g' in _t: GROUPS.setdefault(_t['g'], []).append(_i)

# (文案, 类型, 数值)
CHANCE = [
 ('高铁票抢到了！直达起点', 'goto', 0), ('公司派你去北京出差', 'goto', 39), ('去西安吃一碗泡馍', 'goto', 24),
 ('去长春看雪', 'goto', 11), ('赶火车：前往北站', 'goto', 5), ('导航出错，后退 3 格', 'back', 3),
 ('开车玩手机，直接入狱', 'jail', 0), ('获得一张出狱卡', 'card', 0), ('年终奖到账', 'cash', 150),
 ('闲置转卖，小赚一笔', 'cash', 50), ('超速罚款', 'cash', -15), ('手滑买了全套露营装备', 'cash', -80),
 ('房屋大修：每栋房 25，每座酒店 100', 'repair', (25, 100)), ('你请客！给每位玩家 25', 'each', -25),
 ('转发锦鲤成功', 'cash', 100), ('手机掉进火锅里', 'cash', -60)]
CHEST = [
 ('回到起点，重新出发', 'goto', 0), ('银行算错账，多给了你', 'cash', 200), ('体检费', 'cash', -50),
 ('基金居然涨了', 'cash', 50), ('获得一张出狱卡', 'card', 0), ('冒充专家被抓，入狱', 'jail', 0),
 ('今天你生日！每位玩家送你 20', 'each', 20), ('退税到账', 'cash', 20), ('论文获奖', 'cash', 100),
 ('保险到期返还', 'cash', 100), ('交学费', 'cash', -100), ('健身卡办了没去', 'cash', -50),
 ('外婆塞给你一个红包', 'cash', 88), ('街道改造：每栋房 40，每座酒店 115', 'repair', (40, 115)),
 ('捡到钱包归还，获得感谢金', 'cash', 25), ('继承远房亲戚的遗产', 'cash', 100)]

# 扶弱：只作用于总资产最低、且低于平均值 thr 的那一位（第 4 轮起）
AID = {0: dict(go=0, off=0.0, park=0.5, thr=0), 1: dict(go=50, off=0.10, park=1.0, thr=0.8),
       2: dict(go=100, off=0.25, park=1.0, thr=0.9)}
T = dict(roll=45, buy=40, end=45, debt=90, trade=45, auc0=14, auc=8)
SEAT_BONUS = 20

class GameError(Exception): pass

def need(c, msg):
    if not c: raise GameError(msg)

class Game:
    def __init__(self, s): self.s = s

    @classmethod
    def new(cls, players, minutes=60, aid=1, now=0.0, seed=None, seat_bonus=SEAT_BONUS):
        seed = seed or secrets.token_hex(32)
        g = cls(dict(seed=seed, commit=hashlib.sha256(seed.encode()).hexdigest(), ctr=0, dice_log=[],
            minutes=minutes, aid=aid, start=now, end_at=now + minutes*60 if minutes else 0, round=1, turn=0, phase='roll',
            dice=None, dbl=0, again=False, debts=[], pend=0, auc=None, trade=None, tn=0, nag={}, pool=0, buy=None,
            deadline=0, busy=now, ev=[], evn=0, log=[], over=None, chance=[], chest=[], ps=[],
            pr=[None if 'g' not in t else dict(o=-1, h=0, m=False) for t in BOARD]))
        ps = list(players); g._shuffle(ps)
        for i, p in enumerate(ps):
            g.s['ps'].append(dict(id=p['id'], name=p['name'], bot=p.get('bot', False), auto=False, miss=0,
                face=p.get('face', '🙂'), cash=1500 + seat_bonus*i, pos=0, jail=0, cards=0, out=False, rank=0,
                st=dict(rin=0, rout=0, jail=0, dbl=0, build=0, trade=0, aid=0, card=0)))
        g.log('游戏开始，顺序：' + ' → '.join(p['name'] for p in g.s['ps']))
        g._phase('roll', now)
        return g

    # ---------- 随机：HMAC(seed, 计数器)，开局公布 sha256(seed)，结束公开 seed ----------
    def _rand(self, n):
        c = self.s['ctr']; self.s['ctr'] += 1
        return int.from_bytes(hmac.new(self.s['seed'].encode(), str(c).encode(), 'sha256').digest()[:8], 'big') % n
    def _shuffle(self, a):
        for i in range(len(a)-1, 0, -1):
            j = self._rand(i+1); a[i], a[j] = a[j], a[i]

    # ---------- 工具 ----------
    def log(self, t):
        self.s['log'] = (self.s['log'] + [t])[-80:]
    def ev(self, k, **kw):
        self.s['evn'] += 1; self.s['ev'] = (self.s['ev'] + [dict(i=self.s['evn'], k=k, **kw)])[-40:]
    def P(self, i): return self.s['ps'][i]
    def alive(self): return [i for i, p in enumerate(self.s['ps']) if not p['out']]
    def owned(self, i): return [t for t, r in enumerate(self.s['pr']) if r and r['o'] == i]
    def full(self, i, g): return all(self.s['pr'][t]['o'] == i for t in GROUPS[g])
    def net(self, i):
        v = self.P(i)['cash']
        for t in self.owned(i):
            r, b = self.s['pr'][t], BOARD[t]
            v += (b['price']//2 if r['m'] else b['price']) + r['h']*b.get('cost', 0)
        return v
    def liquid(self, i):
        v = self.P(i)['cash']
        for t in self.owned(i):
            r, b = self.s['pr'][t], BOARD[t]
            v += (0 if r['m'] else b['price']//2) + r['h']*b.get('cost', 0)//2
        return v
    def weakest(self):
        a = self.alive(); cfg = AID[self.s['aid']]
        if not cfg['thr'] or len(a) < 2 or self.s['round'] < 4: return -1
        n = sorted((self.net(i), i) for i in a)
        if n[0][0] == n[1][0] or n[0][0] >= cfg['thr']*sum(x for x, _ in n)/len(n): return -1
        return n[0][1]
    def _phase(self, ph, now):
        self.s['phase'] = ph; self.s['deadline'] = max(now, self.s['busy']) + T.get(ph, 45)
    def _cash(self, i, d):
        self.P(i)['cash'] += d
        if d: self.ev('cash', p=i, d=d)
    def rent(self, t, dice):
        r, b = self.s['pr'][t], BOARD[t]
        if r['o'] < 0 or r['m']: return 0
        n = sum(self.s['pr'][x]['o'] == r['o'] for x in GROUPS[b['g']])
        if b['k'] == 'rail': return 25 * 2**(n-1)
        if b['k'] == 'util': return dice * (10 if n == 2 else 4)
        if r['h']: return b['rent'][r['h']]
        return b['rent'][0] * (2 if n == len(GROUPS[b['g']]) else 1)

    # ---------- 移动与落点 ----------
    def _go(self, i):
        w = self.weakest() == i; x = AID[self.s['aid']]['go'] if w else 0
        self._cash(i, 200 + x); self.P(i)['st']['aid'] += x
        self.log(f"{self.P(i)['name']} 经过起点，领 200" + (f"＋低保 {x}" if x else ''))
    def _move(self, i, steps, now):
        p = self.P(i); a = p['pos']; p['pos'] = (a + steps) % 40
        self.ev('move', p=i, a=a, n=steps); self.s['busy'] = max(now, self.s['busy']) + 0.16*abs(steps) + 0.4
        if steps > 0 and a + steps >= 40: self._go(i)
        self._land(i, now)
    def _jail(self, i):
        p = self.P(i); self.ev('jump', p=i, b=10); p['pos'] = 10; p['jail'] = 1; p['st']['jail'] += 1
        self.s['again'] = False; self.log(f"🚔 {p['name']} 进了监狱")
    def _owe(self, i, amt, to=-1, why=''):
        if amt > 0: self.s['debts'].append(dict(p=i, to=to, amt=amt, why=why))
    def _land(self, i, now):
        p = self.P(i); t = p['pos']; b = BOARD[t]; r = self.s['pr'][t]
        if r:
            if r['o'] < 0:
                self.s['buy'] = t; return
            if r['o'] != i:
                full = self.rent(t, sum(self.s['dice'])); amt = full
                if full and self.weakest() == i:
                    amt = round(full * (1 - AID[self.s['aid']]['off'])); p['st']['aid'] += full - amt
                if r['m']: self.log(f"{b['n']} 已抵押，{p['name']} 免租")
                self._owe(i, amt, r['o'], f"{b['n']} 租金" + (f"（扶弱减 {full-amt}）" if amt < full else ''))
        elif b['k'] == 'tax': self._owe(i, b['amt'], -1, b['n'])
        elif b['k'] == 'gojail': self._jail(i)
        elif b['k'] == 'park':
            w = self.weakest() == i; x = int(self.s['pool'] * (AID[self.s['aid']]['park'] if w else 0.5))
            if x:
                self.s['pool'] -= x; self._cash(i, x); self.log(f"🎁 {p['name']} 从公益金领到 {x}")
        elif b['k'] in ('chance', 'chest'): self._card(i, b['k'], now)
    def _card(self, i, kind, now):
        src = CHANCE if kind == 'chance' else CHEST
        if not self.s[kind]:
            d = list(range(len(src))); self._shuffle(d); self.s[kind] = d
        text, k, v = src[self.s[kind].pop()]
        p = self.P(i); p['st']['card'] += 1; self.ev('card', p=i, t=text, c=kind); self.s['busy'] = max(now, self.s['busy']) + 1.8
        self.log(f"🃏 {p['name']}：{text}" + (f"（{v:+d}）" if k == 'cash' else ''))
        if k == 'cash': self._cash(i, v) if v > 0 else self._owe(i, -v, -1, text)
        elif k == 'goto': self._move(i, (v - p['pos']) % 40 or 40, now)
        elif k == 'back': self._move(i, -v, now)
        elif k == 'jail': self._jail(i)
        elif k == 'card': p['cards'] += 1
        elif k == 'repair':
            hs = [self.s['pr'][t]['h'] for t in self.owned(i)]
            self._owe(i, sum(v[1] if h == 5 else v[0]*h for h in hs), -1, text)
        elif k == 'each':
            for j in self.alive():
                if j == i: continue
                if v < 0: self._owe(i, -v, j, '请客')
                else:
                    x = min(v, self.P(j)['cash']); self._cash(j, -x); self._cash(i, x)

    # ---------- 结算推进 ----------
    def _settle(self, now):
        """清债 → 待走步数 → 待买 → 回合结束/再掷。"""
        s = self.s
        while True:
            while s['debts']:
                d = s['debts'][0]; p = self.P(d['p'])
                if p['cash'] < d['amt']:
                    if s['phase'] != 'debt':
                        self._phase('debt', now); self.log(f"⚠️ {p['name']} 欠 {d['amt']}（{d['why']}），需要筹钱")
                    return
                s['debts'].pop(0); self._cash(d['p'], -d['amt'])
                if d['to'] >= 0:
                    self._cash(d['to'], d['amt']); p['st']['rout'] += d['amt']; self.P(d['to'])['st']['rin'] += d['amt']
                    self.log(f"{p['name']} 付给 {self.P(d['to'])['name']} {d['amt']}（{d['why']}）")
                else:
                    s['pool'] += d['amt']; self.log(f"{p['name']} 缴 {d['amt']}（{d['why']}）进公益金")
            if s['pend']:
                n = s['pend']; s['pend'] = 0; self._move(s['turn'], n, now); continue
            break
        if s['buy'] is not None: return self._phase('buy', now)
        self._phase('roll' if s['again'] else 'end', now)
    def _next(self, now):
        s = self.s; a = self.alive()
        if len(a) <= 1: return self._finish()
        n = s['turn']
        while True:
            n = (n + 1) % len(s['ps'])
            if n == 0:
                if s['end_at'] and now >= s['end_at']: return self._finish()
                s['round'] += 1
            if not self.P(n)['out']: break
        s.update(turn=n, again=False, dbl=0, tn=0, buy=None, pend=0, debts=[], dice=None)
        self._phase('roll', now)
    def _finish(self):
        s = self.s; a = sorted(self.alive(), key=lambda i: -self.net(i))
        for r, i in enumerate(a): self.P(i)['rank'] = r + 1
        s['phase'] = 'over'; s['trade'] = s['auc'] = None
        def top(k, title, ic):
            i = max(range(len(s['ps'])), key=lambda j: self.P(j)['st'][k]); v = self.P(i)['st'][k]
            return dict(p=i, t=title, ic=ic, v=v) if v else None
        s['over'] = dict(win=a[0], aw=[x for x in (top('rin','包租之王','🏠'), top('rout','散财童子','💸'), top('jail','监狱常客','🚔'),
            top('dbl','对子大师','🎲'), top('build','基建狂魔','🏗️'), top('trade','谈判专家','🤝'), top('card','天选之人','🃏')) if x])
        self.log(f"🏆 {self.P(a[0])['name']} 获胜！"); self.ev('win', p=a[0])
    def _bankrupt(self, i, to, now):
        s = self.s; p = self.P(i); p['rank'] = len(self.alive()); p['out'] = True
        for t in self.owned(i):
            r = s['pr'][t]; p['cash'] += r['h'] * BOARD[t].get('cost', 0) // 2; r['h'] = 0
            if to >= 0: r['o'] = to
            else: r.update(o=-1, m=False)
        if to >= 0: self._cash(to, p['cash']); self.P(to)['cards'] += p['cards']
        p.update(cash=0, cards=0); self.ev('bust', p=i)
        self.log(f"💥 {p['name']} 破产" + (f"，资产归 {self.P(to)['name']}" if to >= 0 else '，地产重新开放购买'))
        self._next(now)

    # ---------- 玩家操作 ----------
    def act(self, i, a, d=None, now=0.0):
        s = self.s; d = d or {}; ph = s['phase']; p = self.P(i)
        need(ph != 'over', '游戏已结束'); need(not p['out'], '你已破产')
        if a in ('accept', 'reject', 'cancel'): return self._trade_reply(i, a, d, now)
        need(not s['trade'], '等待交易答复')
        if a in ('bid', 'pass'): return self._auction(i, a, d, now)
        need(i == s['turn'], '还没轮到你')
        if a in ('build', 'sell', 'mort', 'unmort'):
            t = d.get('t'); need(isinstance(t, int) and 0 <= t < 40 and s['pr'][t], '无效地块')
            need(ph in ('roll', 'end', 'debt'), '现在不能操作地产')
            need(ph != 'debt' or a in ('sell', 'mort'), '先还清欠款')
            self._manage(i, a, t)
            if ph == 'debt': self._settle(now)
            else: s['deadline'] = max(s['deadline'], now + 15)
            return
        if a == 'roll':
            need(ph == 'roll', '现在不能掷骰'); return self._roll(i, now)
        if a in ('bail', 'usecard'):
            need(ph == 'roll' and p['jail'], '你不在监狱')
            if a == 'bail':
                need(p['cash'] >= 50, '现金不足'); self._cash(i, -50); s['pool'] += 50
            else:
                need(p['cards'], '没有出狱卡'); p['cards'] -= 1
            p['jail'] = 0; self.log(f"{p['name']} 出狱了"); return
        if a in ('buy', 'skip'):
            need(ph == 'buy', '没有可买的地'); t = s['buy']; b = BOARD[t]
            if a == 'buy':
                need(p['cash'] >= b['price'], '现金不足'); self._cash(i, -b['price']); s['pr'][t]['o'] = i; s['buy'] = None
                self.log(f"{p['name']} 花 {b['price']} 买下 {b['n']}"); self.ev('buy', p=i, t=t); return self._settle(now)
            s['buy'] = None; s['auc'] = dict(t=t, bid=0, lead=-1, passed=[]); s['phase'] = 'auction'
            s['deadline'] = now + T['auc0']; self.log(f"🔨 {b['n']} 开始拍卖"); return
        if a == 'trade': return self._propose(i, d, now)
        if a == 'end':
            need(ph == 'end', '现在不能结束回合'); return self._next(now)
        if a == 'bust':
            need(ph == 'debt', '你没有欠款'); x = s['debts'][0]
            need(self.liquid(i) < x['amt'], '卖房或抵押后还能还清，不能破产'); return self._bankrupt(i, x['to'], now)
        raise GameError('未知操作')
    def _roll(self, i, now):
        s = self.s; p = self.P(i); c = s['ctr']; d = [self._rand(6)+1, self._rand(6)+1]; n = sum(d); eq = d[0] == d[1]
        s['dice'] = d; s['dice_log'].append([c, i, d[0], d[1]]); s['again'] = False
        self.ev('dice', p=i, d=d); s['busy'] = max(now, s['busy']) + 1.1
        self.log(f"🎲 {p['name']} 掷出 {d[0]}+{d[1]}")
        if eq: p['st']['dbl'] += 1
        if p['jail']:
            if eq: p['jail'] = 0; self.log(f"{p['name']} 掷出对子，出狱"); s['pend'] = n
            elif p['jail'] >= 3: p['jail'] = 0; self._owe(i, 50, -1, '保释金'); s['pend'] = n
            else: p['jail'] += 1
            return self._settle(now)
        if eq:
            s['dbl'] += 1
            if s['dbl'] == 3:
                self.log('连续三次对子，超速！'); self._jail(i); return self._settle(now)
            s['again'] = True
        s['pend'] = n; self._settle(now)
    def can(self, i, a, t):
        s = self.s; r = s['pr'][t]; b = BOARD[t]; p = self.P(i); g = GROUPS[b['g']]
        if r['o'] != i: return '不是你的地'
        hs = [s['pr'][x]['h'] for x in g]
        if a in ('build', 'sell') and b['k'] != 'street': return '这里不能盖房'
        if a == 'build':
            if not self.full(i, b['g']): return '需要集齐同色地块'
            if any(s['pr'][x]['m'] for x in g): return '同色地块有抵押'
            if r['h'] >= 5: return '已是酒店'
            if r['h'] > min(hs): return '需要均匀盖房'
            if p['cash'] < b['cost']: return '现金不足'
        elif a == 'sell':
            if not r['h']: return '没有房子'
            if r['h'] < max(hs): return '需要均匀卖房'
        elif a == 'mort':
            if r['m']: return '已抵押'
            if any(hs): return '先卖掉同色地块的房子'
        elif a == 'unmort':
            if not r['m']: return '没有抵押'
            if p['cash'] < b['price']*55//100: return '现金不足'
    def _manage(self, i, a, t):
        e = self.can(i, a, t); need(not e, e)
        r = self.s['pr'][t]; b = BOARD[t]; nm = self.P(i)['name']
        if a == 'build':
            r['h'] += 1; self._cash(i, -b['cost']); self.P(i)['st']['build'] += 1; self.ev('build', p=i, t=t)
            self.log(f"🏗️ {nm} 在 {b['n']} " + ('建成酒店' if r['h'] == 5 else f"盖了第 {r['h']} 栋房"))
        elif a == 'sell': r['h'] -= 1; self._cash(i, b['cost']//2); self.log(f"{nm} 卖掉 {b['n']} 一栋房")
        elif a == 'mort': r['m'] = True; self._cash(i, b['price']//2); self.log(f"{nm} 抵押 {b['n']}")
        else: r['m'] = False; self._cash(i, -(b['price']*55//100)); self.log(f"{nm} 赎回 {b['n']}")

    def _auction(self, i, a, d, now):
        s = self.s; x = s['auc']; need(x, '没有拍卖'); need(i not in x['passed'], '你已退出本次拍卖')
        if a == 'pass':
            need(i != x['lead'], '你是当前最高价'); x['passed'].append(i)
        else:
            v = d.get('v'); need(type(v) is int and v > x['bid'], '出价要高于当前价'); need(v <= self.P(i)['cash'], '现金不足')
            x['bid'] = v; x['lead'] = i; s['deadline'] = max(s['deadline'], now + T['auc']); self.ev('bid', p=i, v=v)
        if not [j for j in self.alive() if j not in x['passed'] and j != x['lead']]: self._hammer(now)
    def _hammer(self, now):
        s = self.s; x = s['auc']; s['auc'] = None; n = BOARD[x['t']]['n']
        if x['lead'] >= 0:
            self._cash(x['lead'], -x['bid']); s['pr'][x['t']]['o'] = x['lead']; self.ev('buy', p=x['lead'], t=x['t'])
            self.log(f"🔨 {self.P(x['lead'])['name']} 以 {x['bid']} 拍得 {n}")
        else: self.log(f"{n} 流拍")
        self._settle(now)

    def _tradable(self, i, ts):
        for t in ts:
            r = self.s['pr'][t]; need(r and r['o'] == i, '地产归属不对')
            need(BOARD[t]['k'] != 'street' or not any(self.s['pr'][x]['h'] for x in GROUPS[BOARD[t]['g']]), '同色有房子的地不能交易')
    def _propose(self, i, d, now):
        s = self.s; need(s['phase'] in ('roll', 'end'), '现在不能交易'); need(s['tn'] < 4, '本回合提议次数已用完')
        to, give, get, cash = d.get('to'), d.get('give', []), d.get('get', []), d.get('cash', 0)
        need(type(to) is int and 0 <= to < len(s['ps']) and to != i and not self.P(to)['out'], '对象无效')
        for a in (give, get):
            need(isinstance(a, list) and len(a) <= 28 and all(type(t) is int and 0 <= t < 40 for t in a) and len(set(a)) == len(a), '地块无效')
        need(type(cash) is int, '金额无效'); need(give or get, '至少包含一块地')
        self._tradable(i, give); self._tradable(to, get)
        need(cash <= self.P(i)['cash'], '你的现金不足'); need(-cash <= self.P(to)['cash'], '对方现金不足')
        s['tn'] += 1; s['trade'] = dict(id=s['evn'], f=i, to=to, give=give, get=get, cash=cash, left=max(10, s['deadline']-now), dl=now+T['trade'])
        self.ev('trade', p=i, to=to); self.log(f"🤝 {self.P(i)['name']} 向 {self.P(to)['name']} 提议交易")
    def _trade_reply(self, i, a, d, now):
        s = self.s; x = s['trade']; need(x, '交易已失效'); need('id' not in d or d['id'] == x['id'], '交易已变化')
        need(i == (x['f'] if a == 'cancel' else x['to']), '不是你的交易')
        s['trade'] = None; s['deadline'] = now + x['left']
        if a != 'accept': return self.log('交易已' + ('撤回' if a == 'cancel' else '被拒绝'))
        for t in x['give']: s['pr'][t]['o'] = x['to']
        for t in x['get']: s['pr'][t]['o'] = x['f']
        self._cash(x['f'], -x['cash']); self._cash(x['to'], x['cash'])
        for j in (x['f'], x['to']): self.P(j)['st']['trade'] += 1
        n = lambda ts: '、'.join(BOARD[t]['n'] for t in ts) or '—'
        c = x['cash']; self.log(f"✅ 成交：{self.P(x['f'])['name']} 出 {n(x['give'])}{'＋%d' % c if c > 0 else ''}，"
                                f"{self.P(x['to'])['name']} 出 {n(x['get'])}{'＋%d' % -c if c < 0 else ''}")

    def forfeit(self, i, now):
        """主动退出：交给电脑托管，保证对局不中断。"""
        self.P(i)['auto'] = True

    # ---------- 视图 ----------
    def view(self, now):
        s = self.s; hide = {'seed', 'nag', 'chance', 'chest', 'dice_log', 'ctr'}
        v = {k: x for k, x in s.items() if k not in hide}; v['now'] = now; v['weak'] = self.weakest()
        v['ps'] = [dict(p, net=self.net(i)) for i, p in enumerate(s['ps'])]
        if s['phase'] == 'over': v['seed'] = s['seed']; v['dice_log'] = s['dice_log']
        return v
