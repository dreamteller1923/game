"""电脑玩家的决策。只接收 Game.bot_view() 给出的公开信息和自己的底牌，看不到别人的牌。

思路：用胜率与底池赔率做近似最优的价值判断，再按性格混入诈唬、慢打和抓诈，使打法难以预测。
"""
import random
from types import SimpleNamespace

from engine import DECK, MAX_SEATS, RANK, strength

# 打法。loose 入池宽松度，aggr 进攻性，bluff 诈唬频率，sticky 跟注黏度，trap 慢打概率
TRAITS = ('loose', 'aggr', 'bluff', 'sticky', 'trap')
STYLES = {
    '石头': (0.6, 0.6, 0.35, -0.01, 0.1),
    '稳健': (0.85, 0.65, 0.8, 0, 0.15),
    '激进': (1.3, 0.9, 1.5, 0.01, 0.08),
    '疯狂': (1.7, 1.0, 2.2, 0.03, 0.03),
    '黏人': (1.4, 0.35, 0.45, 0.07, 0.2),
    '狡猾': (1.05, 0.7, 1.25, 0.02, 0.4),
}
NAMES = ['阿尔法', '老千层', '河牌侠', '慢半拍', '铁公鸡', '大忽悠', '笑面虎', '算盘哥', '冷面', '跟到底', '小狐狸', '赌城客']


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


class Brain:
    """一名电脑的打法与情绪。打法不固定：打一阵会换挡，大输大赢和对手的习惯也会促使它改变。"""

    def __init__(self, rnd=random):
        self.tilt = 0                # 输掉大底池后短暂上头：打得更松、更爱诈唬
        self.hand_no, self.bluffing = -1, False
        self.bored = 0               # 连续几局没有入池；越久越手痒，避免一直弃牌
        self.switch(rnd, list(STYLES))
        for k, v in self.target.items():
            setattr(self, k, v)

    def switch(self, rnd, styles, weights=None, hands=None):
        """换成另一种打法；数值在随后几局里逐渐过渡，不会突然变脸。"""
        self.style = rnd.choices(styles, weights)[0]
        self.target = {k: v * (0.85 + rnd.random() * 0.3) for k, v in zip(TRAITS, STYLES[self.style])}     # 同一打法之间也略有差别
        self.hands_left = hands or rnd.randint(6, 14)

    def after_hand(self, lost, big_blind, won_uncontested, rnd=random, fold_rate=0.5):
        """每局结束后更新情绪与打法；lost 为负表示赢。fold_rate 是对手面对下注时的弃牌率。

        返回是否主动亮出成功的诈唬。
        """
        show = won_uncontested and self.bluffing and rnd.random() < 0.25
        self.tilt = 1 if lost > 40 * big_blind else max(0, self.tilt - 0.2)
        self.hands_left -= 1
        if lost > 40 * big_blind and rnd.random() < 0.7:             # 大输：有人急着翻本，有人缩起来
            self.switch(rnd, ['激进', '疯狂', '黏人', '稳健', '石头'], [3, 2, 1, 2, 2], rnd.randint(3, 7))
        elif lost < -40 * big_blind and rnd.random() < 0.5:          # 大赢：气势正旺
            self.switch(rnd, ['激进', '狡猾', '疯狂'], [3, 3, 1], rnd.randint(4, 9))
        elif self.hands_left <= 0:
            others = [s for s in STYLES if s != self.style]
            weights = dict.fromkeys(STYLES, 1.0)
            if fold_rate > 0.55:                                     # 对手爱弃牌：多施压
                weights.update({'激进': 3, '疯狂': 2, '狡猾': 2})
            elif fold_rate < 0.4:                                    # 对手爱跟注：少诈唬，等好牌
                weights.update({'稳健': 3, '石头': 2, '疯狂': 0.3})
            self.switch(rnd, others, [weights[s] for s in others])
        for k, v in self.target.items():
            setattr(self, k, getattr(self, k) + (v - getattr(self, k)) * 0.5)
        return show


# ---- 起手牌强度：Chen 公式换算成百分位，0 最强，1 最弱 ----
def _chen(a, b):
    hi, lo = max(RANK[a], RANK[b]), min(RANK[a], RANK[b])
    base = {14: 10, 13: 8, 12: 7, 11: 6}.get(hi, hi / 2)
    if hi == lo:
        return max(5, base * 2)
    gap = hi - lo - 1
    s = base - {0: 0, 1: 1, 2: 2, 3: 4}.get(gap, 5)
    if a[1] == b[1]:
        s += 2
    if gap <= 1 and hi < 12:
        s += 1
    return s + hi / 100 + lo / 1000  # 小数部分只用来区分同分的牌


def _percentiles():
    pairs = [(a, b) for i, a in enumerate(DECK) for b in DECK[i + 1:]]
    first, table = {}, {}
    for i, (a, b) in enumerate(sorted(pairs, key=lambda h: -_chen(*h))):
        kind = (frozenset((a[0], b[0])), a[1] == b[1])
        table[a, b] = table[b, a] = first.setdefault(kind, i / len(pairs))
    return table


PERCENTILE = _percentiles()


def percentile(hole):
    return PERCENTILE[hole[0], hole[1]]


def has_draw(hole, board):
    """同花听牌或两头顺听牌（须用到自己的底牌）。"""
    if not 3 <= len(board) <= 4:
        return False
    cards = hole + board
    if any(sum(x[1] == c[1] for x in cards) == 4 for c in hole):
        return True
    ranks, mine = {RANK[c] for c in cards}, {RANK[c] for c in hole}
    for lo in range(2, 11):
        run = {lo, lo + 1, lo + 2, lo + 3}
        if run <= ranks and run & mine:
            return True
    return False


def connects(hole, board):
    """底牌是否与公共牌有像样的联系：对子、听牌或成同花。"""
    a, b = hole
    if a[0] == b[0] or any(c[0] in (a[0], b[0]) for c in board):
        return True
    need = 3 if a[1] == b[1] else 4
    return any(sum(x[1] == h[1] for x in board) >= need for h in hole) or has_draw(hole, board)


def equity(hole, board, opponents, rnd=random, budget=1200):
    """根据对手本局的公开行动估计其手牌范围，再用随机模拟计算胜率。"""
    deck = [c for c in DECK if c not in hole and c not in board]
    ranges = [(0.1 if o['pfRaises'] >= 2 else 0.3 if o['pfRaises'] == 1 else 0.6 if o['entered'] else 0.95,
               o['aggression'] and len(board) >= 3) for o in opponents]
    sims = max(60, round(budget / (len(opponents) + 1)))
    rand, size, won = rnd.random, len(deck), 0.0
    for _ in range(sims):
        n = size

        def draw():                  # 抽出的牌换到末尾，不会重复
            nonlocal n
            i = int(rand() * n)
            n -= 1
            deck[i], deck[n] = deck[n], deck[i]
            return deck[n]
        hands = []
        for limit, aggressive in ranges:
            for tries in range(11):
                h = [draw(), draw()]
                ok = tries == 10 or PERCENTILE[h[0], h[1]] <= limit or rand() < 0.05
                # 翻牌后主动下注过的人多半有牌，但也保留诈唬的可能
                if ok and tries < 10 and aggressive and rand() > 0.3:
                    ok = connects(h, board)
                if ok:
                    break
                n += 2
            hands.append(h)
        full = board + [draw() for _ in range(5 - len(board))]
        mine, ties = strength(hole + full), 1
        for h in hands:
            v = strength(h + full)
            if v > mine:
                break
            ties += v == mine
        else:
            won += 1 / ties
    return won / sims


# ---- 决策 ----
def decide(view, brain, rnd=random, budget=1200):
    """返回 (操作, 加注到的金额或 None)。"""
    if brain.hand_no != view['handNo']:
        brain.hand_no, brain.bluffing = view['handNo'], False
        brain.bored += 1             # 主动入池后清零
    rules = view['legal']
    me = next(p for p in view['players'] if p['id'] == view['me'])
    opponents = [p for p in view['players'] if p['inHand'] and not p['folded'] and p is not me]
    button = next((p['seat'] for p in view['players'] if p['button']), 0)

    def order(p):                    # 离庄家越近越晚行动，庄家自己最后
        return (p['seat'] - button - 1) % MAX_SEATS
    prize = view.get('squidValue', 0)            # 赢下本局还能拿到鱿鱼，相当于底池更大
    # 筹码领先时主动施压：纯数学上筹码多少不影响打法，但一直等好牌很无趣。领先一倍半起步，三倍封顶
    whole = me['chips'] + me['bet']
    others = [p['chips'] + p['bet'] for p in view['players'] if p is not me and p['inHand']]
    lead = clamp((whole * len(others) / max(1, sum(others)) - 1.2) / 1.8, 0, 1)
    c = SimpleNamespace(
        lead=lead,
        rules=rules, me=me, rnd=rnd, brain=brain, budget=budget, view=view, opponents=opponents,
        odds=rules['toCall'] / ((view['pot'] + rules['toCall']) or 1), bb=view['config']['bb'],
        aggr=clamp(brain.aggr + brain.tilt * 0.15 + lead * 0.25, 0, 1), bluff=brain.bluff * (1 + brain.tilt * 0.5 + lead * 0.6),
        prize=prize, eager=1 + min(0.6, prize / view['config']['bb'] / 20),
        behind=sum(not p['allIn'] and order(p) > order(me) for p in opponents))
    if view['phase'] != 'preflop':
        return _postflop(c)
    move = _preflop(c)
    if move[0] in ('call', 'raise'):
        brain.bored = 0
    return move


def _passive(c):
    return ('check' if c.rules['canCheck'] else 'fold'), None


def _call(c):
    return ('check' if c.rules['canCheck'] else 'call'), None


def _raise_to(c, target):
    """下注到 target；投入超过大半筹码时干脆全下，避免留下尴尬的零头。"""
    if not c.rules['canRaise']:
        return _call(c)
    unit, most = c.view['config']['sb'], c.rules['maxTo']
    to = clamp(round(target / unit) * unit, c.rules['minTo'], most)
    return 'raise', (most if to > most * 0.65 else to)


def _preflop(c):
    rules, me, rand, brain, bb, odds = c.rules, c.me, c.rnd.random, c.brain, c.bb, c.odds
    q = percentile(me['hole'])
    loose = brain.loose * (1 + brain.tilt * 0.35) * c.eager * (1 + 0.35 * c.lead) * (1 + 0.08 * clamp(brain.bored - 2, 0, 8))
    seats = sum(p['inHand'] for p in c.view['players'])
    whole = me['chips'] + me['bet']
    stack = whole / bb
    raises = c.view['raises']        # 本轮已有的加注次数
    limpers = sum(p['entered'] and p['bet'] <= bb for p in c.opponents)

    # 筹码很短时只在全下和弃牌之间选择
    if stack <= 10 and rules['canRaise']:
        push = (0.12 if raises else 0.5 if seats <= 2 else 0.3 - min(c.behind, 6) * 0.025) * loose * (1.5 if stack < 5 else 1)
        if q < push:
            return _raise_to(c, rules['maxTo'])
        return _call(c) if odds < 0.15 and not rules['canCheck'] else _passive(c)

    if raises == 0:
        # 人越少、位置越靠后，开局加注越宽
        opening = clamp((0.7 if seats <= 2 else 0.48 - min(seats - 3, 5) * 0.03 - c.behind * 0.035) * loose, 0.08, 0.85)
        size = bb * (2.2 + rand() * 0.8 + limpers)
        if q < opening * (0.6 if limpers else 1):
            return _raise_to(c, size) if rand() < 0.55 + 0.4 * c.aggr else _call(c)
        if rules['canCheck']:
            return _passive(c)
        if rand() < 0.05 * c.bluff and c.behind <= 2 and not limpers:
            return _raise_to(c, size)                        # 偷盲
        # 跟大盲看牌：便宜或者性格黏人时更常见
        return _call(c) if q < opening + brain.sticky * 3 + (0.1 if odds < 0.27 else 0) else _passive(c)

    cost = rules['toCall'] / whole   # 跟注要付出筹码的比例
    premium = (0.055 if raises == 1 else 0.022) * (0.6 + c.aggr * 0.6) * (2 if seats <= 2 else 1)
    target = c.view['currentBet'] * (2.4 + rand() * 0.7) + bb * limpers
    if q < premium and rand() > brain.trap * 0.6:
        return _raise_to(c, target)
    # 偶尔用中等牌反加注诈唬
    if raises == 1 and 0.1 < q < 0.4 and cost < 0.12 and rand() < 0.06 * c.bluff:
        return _raise_to(c, target)
    # 赔率越好跟得越宽，代价越大跟得越紧
    call = (0.18 if raises == 1 else 0.07) * loose * clamp(0.33 / max(odds, 0.05), 0.5, 2) * (1.6 if seats <= 2 else 1) + brain.sticky + 0.04 * c.lead
    if cost > 0.25:
        call = min(call, 0.12 * loose)
    if cost > 0.6:
        call = min(call, 0.07 * loose)
    return _call(c) if q < max(call, premium) else _passive(c)


def _postflop(c):
    rules, me, rand, brain, view, opponents = c.rules, c.me, c.rnd.random, c.brain, c.view, c.opponents
    n = len(opponents)
    river = len(view['board']) == 5
    e = equity(me['hole'], view['board'], opponents, c.rnd, c.budget)
    fair = 1 / (n + 1)

    def above(x):                    # 把阈值按对手人数折算
        return fair + (1 - fair) * (x - 0.1 * c.lead)
    draw = has_draw(me['hole'], view['board'])

    def bet():                       # 价值下注与诈唬使用同一套尺寸，不靠大小泄露牌力
        r = rand()
        size = 0.4 + rand() * 0.1 if r < 0.35 else 0.6 + rand() * 0.15 if r < 0.85 else 0.95 + rand() * 0.25
        return _raise_to(c, view['currentBet'] + size * (view['pot'] + rules['toCall']))

    # 对手越爱弃牌越值得诈唬，越爱跟注越少诈唬
    bluff_rate = 0
    if not any(p['allIn'] for p in opponents):
        fold_rate = sum((p['folds'] + 2) / (p['faced'] + 4) for p in opponents) / n
        bluff_rate = c.bluff * clamp(fold_rate / 0.5, 0.4, 1.6) * {1: 1, 2: 0.45}.get(n, 0.12) * (0.85 if c.behind else 1.2)

    if rules['canCheck']:
        if e > above(0.28):
            brain.bluffing = False
            if e > above(0.7) and not river and rand() < brain.trap:
                return _passive(c)   # 慢打
            return bet() if rand() < 0.6 + 0.38 * c.aggr else _passive(c)
        p = 0.22 * bluff_rate * (2 if draw else 1)           # 有听牌时是半诈唬
        if brain.bluffing:
            p = 0.5 * min(bluff_rate, 1.3)                   # 继续讲上一条街的故事
        if e > fair and not draw:
            p *= 0.3                                         # 有一定摊牌价值就不必诈唬
        brain.bluffing = rand() < p
        return bet() if brain.bluffing else _passive(c)

    cost = rules['toCall'] / (me['chips'] + me['bet'])
    if rules['canRaise'] and view['raises'] < 4 and e > above(0.75 if view['raises'] >= 2 else 0.58):
        brain.bluffing = False
        if not (not river and rand() < brain.trap) and rand() < 0.45 + 0.45 * c.aggr:
            return bet()
        return _call(c)
    if rules['canRaise'] and view['raises'] == 1 and cost < 0.25 and e < fair and rand() < (0.16 if draw else 0.05) * bluff_rate:
        brain.bluffing = True
        return bet()
    brain.bluffing = False
    # 跟注要求胜率高于底池赔率；后面还要付钱时多留余地，听牌有隐含赔率则放宽
    odds = rules['toCall'] / (view['pot'] + c.prize + rules['toCall'])
    need = odds + (0 if river else 0.03) + (0.04 if cost > 0.5 else 0) - brain.sticky - brain.tilt * 0.03 - (0.05 * c.lead if cost < 0.35 else 0)
    if draw and cost < 0.3:
        need -= 0.06
    if e >= need:
        return _call(c)
    # 牌力接近时按一定频率抓诈，避免被人无脑下注赶走
    if n == 1 and e > need - 0.1 and rand() < 0.3:
        return _call(c)
    return _passive(c)
