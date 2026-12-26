"""大富翁规则引擎：纯逻辑，状态是可 JSON 化的 dict，时间由外部传入（便于模拟）。"""
import hashlib, hmac, re, secrets

def _st(name, g, price, rents, cost):
    return dict(k='street', n=name, g=g, price=price, rent=rents, cost=cost)
def _rr(name): return dict(k='rail', n=name, g='R', price=2500)
def _ut(name): return dict(k='util', n=name, g='U', price=1800)

# 街道租金表：地价 → [空地, 1~4 栋房, 酒店]
RENT = {800: [30,110,320,940,1700,2600], 1000: [80,320,850,2400,4100,5500], 1300: [80,320,940,2900,4300,5900], 1500: [100,430,1100,3200,4800,6400],
        1800: [130,540,1600,4800,6600,8000], 2000: [150,640,2000,5400,7500,9600], 2300: [180,750,2100,5900,8000,10100], 2500: [200,850,2400,6400,8500,10600],
        2800: [230,940,2600,7500,9300,11100], 3000: [250,1100,3200,8000,9900,11700], 3300: [280,1200,3500,8500,10400,12200], 3500: [300,1300,3800,9000,10900,12800],
        3800: [330,1400,4200,9600,11700,13500], 4000: [350,1600,4800,10600,12800,14900], 4400: [440,1900,5400,11700,13900,16000], 5000: [630,2100,6400,14900,18100,21300]}
SPECIAL = {'起点': dict(k='go'), '监狱': dict(k='jail'), '公益站': dict(k='park'), '入狱': dict(k='gojail'), '机会': dict(k='chance'),
           '命运': dict(k='chest'), '红包雨': dict(k='gift'), '所得税': dict(k='tax', amt=2000), '奢侈税': dict(k='tax', amt=1000)}

def _board(groups, sides):
    """groups: 'A 盖房价 城市地价 …'；sides: 四条边，每条以角落格开头。"""
    st = {}
    for line in groups:
        g, cost, *cs = line.split()
        for c in cs:
            n, price = re.fullmatch(r'(\D+)(\d+)', c).groups(); st[n] = _st(n, g, int(price), RENT[int(price)], int(cost))
    if '内罗毕' in st: st['内罗毕']['rent'] = [50,210,640,2000,3400,4800]      # 同价但租金略高
    out = []
    for n in ' '.join(sides).split():
        if n in st: out.append(st[n])
        elif n in SPECIAL: out.append(dict(SPECIAL[n], n=n))
        else: out.append(_rr(n) if n in ('机场', '高铁', '邮轮', '热气球') else _ut(n))
    return out

MAPS = {
 # 标准地图 40 格，适合 2–3 人
 'std': dict(n='标准地图', go=2500, util=[50, 125], board=_board(
    ['A 500 开罗800 内罗毕800', 'B 500 新德里1300 曼谷1300 吉隆坡1500', 'C 1000 利马1800 里约1800 哈瓦那2000', 'D 1000 莫斯科2300 柏林2300 罗马2500',
     'E 1500 奥克兰2800 夏威夷2800 悉尼3000', 'F 1500 新加坡3300 迪拜3300 东京3500', 'G 2000 伦敦3800 巴黎3800 上海4000', 'H 2000 北京4400 纽约5000'],
    ['起点 开罗 命运 内罗毕 所得税 机场 新德里 机会 曼谷 吉隆坡', '监狱 利马 电网 里约 哈瓦那 高铁 莫斯科 命运 柏林 罗马',
     '公益站 奥克兰 机会 夏威夷 悉尼 邮轮 新加坡 迪拜 水务 东京', '入狱 伦敦 巴黎 命运 上海 热气球 机会 北京 奢侈税 纽约'])),
 # 环游地图 52 格，适合 4–6 人：多两组城市、一项公用事业和两处红包雨
 'big': dict(n='环游地图', go=3000, util=[50, 125, 200], board=_board(
    ['A 500 开罗800 内罗毕800 开普敦1000', 'B 500 新德里1300 曼谷1300 吉隆坡1500', 'C 1000 利马1800 里约1800 哈瓦那2000', 'I 1000 雅典2000 里斯本2000 威尼斯2300',
     'D 1000 莫斯科2300 柏林2300 罗马2500', 'E 1500 奥克兰2800 夏威夷2800 悉尼3000', 'J 1500 多伦多3000 洛杉矶3000 旧金山3300', 'F 1500 新加坡3300 迪拜3300 东京3500',
     'G 2000 伦敦3800 巴黎3800 上海4000', 'H 2000 北京4400 纽约5000'],
    ['起点 开罗 命运 内罗毕 开普敦 所得税 机场 新德里 机会 曼谷 吉隆坡 红包雨 利马', '监狱 里约 电网 哈瓦那 雅典 命运 高铁 里斯本 威尼斯 机会 莫斯科 柏林 罗马',
     '公益站 奥克兰 机会 夏威夷 悉尼 邮轮 多伦多 洛杉矶 水务 旧金山 新加坡 迪拜 东京', '入狱 伦敦 巴黎 命运 上海 热气球 红包雨 通信 机会 北京 命运 纽约 奢侈税']))}
for _m in MAPS.values():
    _m['groups'] = {}
    for _i, _t in enumerate(_m['board']):
        if 'g' in _t: _m['groups'].setdefault(_t['g'], []).append(_i)
def pick_map(m, n): return m if m in MAPS else ('big' if n >= 4 else 'std')

# (文案, 类型, 数值)
CHANCE = [
 ('环球机票抢到了！直达起点', 'goto', '起点'), ('公司派你去纽约出差', 'goto', '纽约'), ('去悉尼听一场歌剧', 'goto', '悉尼'),
 ('去利马和羊驼合影', 'goto', '利马'), ('赶飞机：前往机场', 'goto', '机场'), ('导航出错，后退 3 格', 'back', 3),
 ('开车玩手机，直接入狱', 'jail', 0), ('获得一张出狱卡', 'card', 0), ('年终奖到账', 'cash', 1500),
 ('闲置转卖，小赚一笔', 'cash', 500), ('超速罚款', 'cash', -150), ('手滑买了全套露营装备', 'cash', -800),
 ('房屋大修：每栋房 250，每座酒店 1000', 'repair', (250, 1000)), ('你请客！共花 750，其他玩家平分', 'each', -750),
 ('转发锦鲤成功', 'cash', 1000), ('手机掉进火锅里', 'cash', -600)]
CHEST = [
 ('回到起点，重新出发', 'goto', '起点'), ('银行算错账，多给了你', 'cash', 2000), ('体检费', 'cash', -500),
 ('基金居然涨了', 'cash', 500), ('获得一张出狱卡', 'card', 0), ('冒充专家被抓，入狱', 'jail', 0),
 ('今天你生日！大家凑份子送你 600', 'each', 600), ('退税到账', 'cash', 200), ('论文获奖', 'cash', 1000),
 ('保险到期返还', 'cash', 1000), ('交学费', 'cash', -1000), ('健身卡办了没去', 'cash', -500),
 ('外婆塞给你一个红包', 'cash', 880), ('街道改造：每栋房 400，每座酒店 1150', 'repair', (400, 1150)),
 ('捡到钱包归还，获得感谢金', 'cash', 250), ('继承远房亲戚的遗产', 'cash', 1000)]

# 扶弱：只作用于总资产最低、且低于平均值 thr 的那一位（第 4 轮起；5 人以上时为最低的两位）
AID = {0: dict(go=0, off=0.0, park=0.5, thr=0), 1: dict(go=500, off=0.10, park=1.0, thr=0.8),
       2: dict(go=1000, off=0.25, park=1.0, thr=0.9)}
START = 15000         # 初始现金
RAIL = 300            # 拥有 1 个交通枢纽时的过路费，每多一个翻倍
BAIL = 500            # 保释金
SEAT_BONUS = 500     # 由 sim.py 校准： 每晚一位出手多给的开局现金
RESTART = 7500       # 每人一次“东山再起”的重启资金

class GameError(Exception): pass

def need(c, msg):
    if not c: raise GameError(msg)

def _upscale(s):
    """旧存档的金额是现在的 1/10，读入时换算。"""
    s['pool'] *= 10
    for p in s['ps']:
        p['cash'] *= 10
        for k in ('rin', 'rout', 'aid'): p['st'][k] *= 10
    for d in s['debts']: d['amt'] *= 10
    if s['auc']: s['auc']['bid'] *= 10
    if s['trade']: s['trade']['cash'] *= 10

class Game:
    def __init__(self, s):
        if not s.get('x10') and s['ps']: _upscale(s)
        s['x10'] = True; s.setdefault('map', 'std'); self.s = s; self.M = MAPS[s['map']]; self.B = self.M['board']; self.G = self.M['groups']
        for p in s['ps']: p.setdefault('re', 1)      # 兼容旧存档

    @classmethod
    def new(cls, players, minutes=60, aid=1, now=0.0, seed=None, seat_bonus=None, map='auto', restart=1):
        if seat_bonus is None: seat_bonus = SEAT_BONUS
        map = pick_map(map, len(players))
        seed = seed or secrets.token_hex(32)
        g = cls(dict(x10=True, seed=seed, commit=hashlib.sha256(seed.encode()).hexdigest(), ctr=0, dice_log=[],
            minutes=minutes, aid=aid, start=now, end_at=now + minutes*60 if minutes else 0, round=1, turn=0, phase='roll',
            dice=None, dbl=0, again=False, debts=[], pend=0, auc=None, trade=None, tn=0, nag={}, pool=0, buy=None,
            busy=now, ev=[], evn=0, log=[], over=None, chance=[], chest=[], ps=[],
            map=map, pr=[None if 'g' not in t else dict(o=-1, h=0, m=False) for t in MAPS[map]['board']]))
        ps = list(players); g._shuffle(ps)
        for i, p in enumerate(ps):
            g.s['ps'].append(dict(id=p['id'], name=p['name'], bot=p.get('bot', False), auto=False,
                face=p.get('face', '🙂'), cash=START + seat_bonus*i, pos=0, jail=0, cards=0, out=False, rank=0, re=restart,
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
    def full(self, i, g): return all(self.s['pr'][t]['o'] == i for t in self.G[g])
    def net(self, i):
        v = self.P(i)['cash']
        for t in self.owned(i):
            r, b = self.s['pr'][t], self.B[t]
            v += (b['price']//2 if r['m'] else b['price']) + r['h']*b.get('cost', 0)
        return v
    def liquid(self, i):
        v = self.P(i)['cash']
        for t in self.owned(i):
            r, b = self.s['pr'][t], self.B[t]
            v += (0 if r['m'] else b['price']//2) + r['h']*b.get('cost', 0)//2
        return v
    def weak(self):
        """当前受扶弱照顾的玩家（可能为空）。"""
        a = self.alive(); cfg = AID[self.s['aid']]
        if not cfg['thr'] or len(a) < 2 or self.s['round'] < 4: return []
        n = sorted((self.net(i), i) for i in a); line = cfg['thr'] * sum(x for x, _ in n) / len(n)
        k = 2 if len(a) >= 5 else 1
        if n[k-1][0] == n[k][0]: k -= 1              # 并列时不偏袒其中一位
        return [i for x, i in n[:k] if x < line]
    def _phase(self, ph, now):
        self.s['phase'] = ph
    def _cash(self, i, d):
        self.P(i)['cash'] += d
        if d: self.ev('cash', p=i, d=d)
    def _pay(self, i, to, d):
        """现金流动；to=-1 表示进公益金。只发一个事件，便于前端画金币飞行。"""
        self.P(i)['cash'] -= d
        if to >= 0: self.P(to)['cash'] += d
        else: self.s['pool'] += d
        if d: self.ev('pay', p=i, to=to, d=d)
    def rent(self, t, dice):
        r, b = self.s['pr'][t], self.B[t]
        if r['o'] < 0 or r['m']: return 0
        n = sum(self.s['pr'][x]['o'] == r['o'] for x in self.G[b['g']])
        if b['k'] == 'rail': return RAIL * 2**(n-1)
        if b['k'] == 'util': return dice * self.M['util'][n-1]
        if r['h']: return b['rent'][r['h']]
        return b['rent'][0] * (2 if n == len(self.G[b['g']]) else 1)

    # ---------- 移动与落点 ----------
    def _go(self, i):
        w = i in self.weak(); x = AID[self.s['aid']]['go'] if w else 0
        base = self.M['go']; self._cash(i, base + x); self.P(i)['st']['aid'] += x
        self.log(f"{self.P(i)['name']} 经过起点，领 {base}" + (f"＋低保 {x}" if x else ''))
    def _move(self, i, steps, now):
        p = self.P(i); a = p['pos']; p['pos'] = (a + steps) % len(self.B)
        self.ev('move', p=i, a=a, n=steps); self.s['busy'] = max(now, self.s['busy']) + 0.16*abs(steps) + 0.4
        if steps > 0 and a + steps >= len(self.B): self._go(i)
        self._land(i, now)
    def _jail(self, i):
        p = self.P(i); j = len(self.B) // 4; self.ev('jump', p=i, b=j); p['pos'] = j; p['jail'] = 1; p['st']['jail'] += 1
        self.s['again'] = False; self.log(f"🚔 {p['name']} 进了监狱")
    def _owe(self, i, amt, to=-1, why=''):
        if amt > 0: self.s['debts'].append(dict(p=i, to=to, amt=amt, why=why))
    def _land(self, i, now):
        p = self.P(i); t = p['pos']; b = self.B[t]; r = self.s['pr'][t]
        if r:
            if r['o'] < 0:
                self.s['buy'] = t; return
            if r['o'] != i:
                full = self.rent(t, sum(self.s['dice'])); amt = full
                if full and i in self.weak():
                    amt = round(full * (1 - AID[self.s['aid']]['off'])); p['st']['aid'] += full - amt
                if r['m']: self.log(f"{b['n']} 已抵押，{p['name']} 免租")
                self._owe(i, amt, r['o'], f"{b['n']} 租金" + (f"（扶弱减 {full-amt}）" if amt < full else ''))
        elif b['k'] == 'tax': self._owe(i, b['amt'], -1, b['n'])
        elif b['k'] == 'gojail': self._jail(i)
        elif b['k'] == 'gift':
            self.ev('gift', p=i); self.log(f"🧧 红包雨！{p['name']} 抢到 1000，其他人各得 200")
            for j in self.alive(): self._cash(j, 1000 if j == i else 200)
        elif b['k'] == 'park':
            w = i in self.weak(); x = int(self.s['pool'] * (AID[self.s['aid']]['park'] if w else 0.5))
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
        elif k == 'goto': self._move(i, (next(t for t, b in enumerate(self.B) if b['n'] == v) - p['pos']) % len(self.B) or 40, now)
        elif k == 'back': self._move(i, -v, now)
        elif k == 'jail': self._jail(i)
        elif k == 'card': p['cards'] += 1
        elif k == 'repair':
            hs = [self.s['pr'][t]['h'] for t in self.owned(i)]
            self._owe(i, sum(v[1] if h == 5 else v[0]*h for h in hs), -1, text)
        elif k == 'each':
            o = [j for j in self.alive() if j != i]; x = abs(v) // len(o)      # 总额固定，与人数无关
            for j in o:
                if v < 0: self._owe(i, x, j, '请客')
                else: self._pay(j, i, min(x, self.P(j)['cash']))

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
                s['debts'].pop(0); self._pay(d['p'], d['to'], d['amt'])
                if d['to'] >= 0:
                    p['st']['rout'] += d['amt']; self.P(d['to'])['st']['rin'] += d['amt']
                    self.log(f"{p['name']} 付给 {self.P(d['to'])['name']} {d['amt']}（{d['why']}）")
                else:
                    self.log(f"{p['name']} 缴 {d['amt']}（{d['why']}）进公益金")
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
        """清算：债主只拿变现所得，地产重新开放；每人有一次东山再起的机会。"""
        s = self.s; p = self.P(i); v = self.liquid(i)
        p['cash'] = v; self._pay(i, to, v)
        if to >= 0: p['st']['rout'] += v; self.P(to)['st']['rin'] += v
        for t in self.owned(i): s['pr'][t].update(o=-1, h=0, m=False)
        got = f"，{self.P(to)['name']} 分得 {v}" if to >= 0 else ''
        p.update(cards=0, jail=0)
        if p['re']:
            p['re'] -= 1; p['cash'] = RESTART; self.ev('reborn', p=i)
            self.log(f"🌱 {p['name']} 破产清算{got}，带着 {RESTART} 东山再起（仅此一次）")
        else:
            p['rank'] = len(self.alive()); p['out'] = True; self.ev('bust', p=i)
            self.log(f"💥 {p['name']} 破产出局{got}，地产重新开放购买")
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
            t = d.get('t'); need(isinstance(t, int) and 0 <= t < len(self.B) and s['pr'][t], '无效地块')
            need(ph in ('roll', 'end', 'debt'), '现在不能操作地产')
            need(ph != 'debt' or a in ('sell', 'mort'), '先还清欠款')
            self._manage(i, a, t)
            if ph == 'debt': self._settle(now)
            return
        if a == 'roll':
            need(ph == 'roll', '现在不能掷骰'); return self._roll(i, now)
        if a in ('bail', 'usecard'):
            need(ph == 'roll' and p['jail'], '你不在监狱')
            if a == 'bail':
                need(p['cash'] >= BAIL, '现金不足'); self._pay(i, -1, BAIL)
            else:
                need(p['cards'], '没有出狱卡'); p['cards'] -= 1
            p['jail'] = 0; self.log(f"{p['name']} 出狱了"); return
        if a in ('buy', 'skip'):
            need(ph == 'buy', '没有可买的地'); t = s['buy']; b = self.B[t]
            if a == 'buy':
                need(p['cash'] >= b['price'], '现金不足'); self._cash(i, -b['price']); s['pr'][t]['o'] = i; s['buy'] = None
                self.log(f"{p['name']} 花 {b['price']} 买下 {b['n']}"); self.ev('buy', p=i, t=t); return self._settle(now)
            s['buy'] = None; s['auc'] = dict(t=t, bid=0, lead=-1, passed=[]); s['phase'] = 'auction'
            self.log(f"🔨 {b['n']} 开始拍卖"); return self._auc_check(now)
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
            elif p['jail'] >= 3: p['jail'] = 0; self._owe(i, BAIL, -1, '保释金'); s['pend'] = n
            else: p['jail'] += 1
            return self._settle(now)
        if eq:
            s['dbl'] += 1
            if s['dbl'] == 3:
                self.log('连续三次对子，超速！'); self._jail(i); return self._settle(now)
            s['again'] = True
        s['pend'] = n; self._settle(now)
    def can(self, i, a, t):
        s = self.s; r = s['pr'][t]; b = self.B[t]; p = self.P(i); g = self.G[b['g']]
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
        r = self.s['pr'][t]; b = self.B[t]; nm = self.P(i)['name']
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
            x['bid'] = v; x['lead'] = i; self.ev('bid', p=i, v=v)
        self._auc_check(now)
    def _auc_check(self, now):
        """拍卖不限时：其他人都放弃才落槌。钱不够加价的人自动放弃，免得大家白等。"""
        x = self.s['auc']; left = [j for j in self.alive() if j not in x['passed'] and j != x['lead']]
        x['passed'] += [j for j in left if self.P(j)['cash'] <= x['bid']]
        if all(j in x['passed'] for j in left): self._hammer(now)
    def _hammer(self, now):
        s = self.s; x = s['auc']; s['auc'] = None; n = self.B[x['t']]['n']
        if x['lead'] >= 0:
            self._cash(x['lead'], -x['bid']); s['pr'][x['t']]['o'] = x['lead']; self.ev('buy', p=x['lead'], t=x['t'])
            self.log(f"🔨 {self.P(x['lead'])['name']} 以 {x['bid']} 拍得 {n}")
        else: self.log(f"{n} 流拍")
        self._settle(now)

    def _tradable(self, i, ts):
        for t in ts:
            r = self.s['pr'][t]; need(r and r['o'] == i, '地产归属不对')
            need(self.B[t]['k'] != 'street' or not any(self.s['pr'][x]['h'] for x in self.G[self.B[t]['g']]), '同色有房子的地不能交易')
    def _propose(self, i, d, now):
        s = self.s; need(s['phase'] in ('roll', 'end'), '现在不能交易'); need(s['tn'] < 4, '本回合提议次数已用完')
        to, give, get, cash = d.get('to'), d.get('give', []), d.get('get', []), d.get('cash', 0)
        need(type(to) is int and 0 <= to < len(s['ps']) and to != i and not self.P(to)['out'], '对象无效')
        for a in (give, get):
            need(isinstance(a, list) and len(a) <= 28 and all(type(t) is int and 0 <= t < len(self.B) for t in a) and len(set(a)) == len(a), '地块无效')
        need(type(cash) is int, '金额无效'); need(give or get, '至少包含一块地')
        self._tradable(i, give); self._tradable(to, get)
        need(cash <= self.P(i)['cash'], '你的现金不足'); need(-cash <= self.P(to)['cash'], '对方现金不足')
        s['tn'] += 1; s['trade'] = dict(id=s['evn'], f=i, to=to, give=give, get=get, cash=cash)
        self.ev('trade', p=i, to=to); self.log(f"🤝 {self.P(i)['name']} 向 {self.P(to)['name']} 提议交易")
    def _trade_reply(self, i, a, d, now):
        s = self.s; x = s['trade']; need(x, '交易已失效'); need('id' not in d or d['id'] == x['id'], '交易已变化')
        need(i == (x['f'] if a == 'cancel' else x['to']), '不是你的交易')
        s['trade'] = None
        if a != 'accept': return self.log('交易已' + ('撤回' if a == 'cancel' else '被拒绝'))
        for t in x['give']: s['pr'][t]['o'] = x['to']
        for t in x['get']: s['pr'][t]['o'] = x['f']
        self._cash(x['f'], -x['cash']); self._cash(x['to'], x['cash'])
        for j in (x['f'], x['to']): self.P(j)['st']['trade'] += 1
        n = lambda ts: '、'.join(self.B[t]['n'] for t in ts) or '—'
        c = x['cash']; self.log(f"✅ 成交：{self.P(x['f'])['name']} 出 {n(x['give'])}{'＋%d' % c if c > 0 else ''}，"
                                f"{self.P(x['to'])['name']} 出 {n(x['get'])}{'＋%d' % -c if c < 0 else ''}")

    def waiting(self):
        """现在大家在等谁操作（座位列表）。"""
        s = self.s; x = s['auc']
        if s['phase'] == 'over': return []
        if s['trade']: return [s['trade']['to']]
        return [i for i in self.alive() if i not in x['passed'] and i != x['lead']] if x else [s['turn']]
    def forfeit(self, i, now):
        """主动退出：交给电脑托管，保证对局不中断。"""
        self.P(i)['auto'] = True

    # ---------- 视图 ----------
    def view(self, now):
        s = self.s; hide = {'seed', 'nag', 'chance', 'chest', 'dice_log', 'ctr'}
        v = {k: x for k, x in s.items() if k not in hide}; v['now'] = now; v['weak'] = self.weak()
        v['ps'] = [dict(p, net=self.net(i)) for i, p in enumerate(s['ps'])]
        if s['phase'] == 'over': v['seed'] = s['seed']; v['dice_log'] = s['dice_log']
        return v
