"""德州扑克规则引擎：不涉及网络与计时，方便单独测试。"""
import random
import uuid
from itertools import combinations

MAX_SEATS = 9
STREETS = ['preflop', 'flop', 'turn', 'river']
STREET_NAMES = {'preflop': '翻牌前', 'flop': '翻牌', 'turn': '转牌', 'river': '河牌'}
HAND_NAMES = ['高牌', '一对', '两对', '三条', '顺子', '同花', '葫芦', '四条', '同花顺', '皇家同花顺']

# 牌用两个字符表示，如 'As'、'Td'
RANKS = '23456789TJQKA'
DECK = [r + s for r in RANKS for s in 'shdc']
RANK = {c: RANKS.index(c[0]) + 2 for c in DECK}
CATEGORY = {(4, 1): 7, (3, 2): 6, (3, 1, 1): 3, (2, 2, 1): 2, (2, 1, 1, 1): 1}
_system_random = random.SystemRandom()


class GameError(Exception):
    """可以直接显示给玩家的错误。"""


def new_deck():
    deck = DECK[:]
    _system_random.shuffle(deck)
    return deck


def pretty(c):
    return {'s': '♠', 'h': '♥', 'd': '♦', 'c': '♣'}[c[1]] + ('10' if c[0] == 'T' else c[0])


# ---- 牌型 ----
def _value(cat, order):
    v = cat
    for i in range(5):
        v = v * 15 + (order[i] if i < len(order) else 0)
    return v


def _straight(ranks):
    """去重后的点数里最大的顺子，返回最高张；A 可以当 1。没有则返回 0。"""
    have = set(ranks)
    if 14 in have:
        have.add(1)
    for hi in range(14, 4, -1):
        if all(r in have for r in range(hi - 4, hi + 1)):
            return hi
    return 0


def _by_ranks(ranks):
    """不考虑同花时的最大牌力；ranks 从大到小排好。"""
    groups = sorted(((ranks.count(r), r) for r in set(ranks)), reverse=True)
    if groups[0][0] == 4:
        return _value(7, [groups[0][1], max(r for r in ranks if r != groups[0][1])])
    if groups[0][0] == 3 and len(groups) > 1 and groups[1][0] >= 2:
        return _value(6, [groups[0][1], max(r for n, r in groups[1:] if n >= 2)])
    hi = _straight(ranks)
    if hi:
        return _value(4, range(hi, hi - 5, -1))
    if groups[0][0] == 3:
        return _value(3, [groups[0][1]] + [r for r in ranks if r != groups[0][1]][:2])
    if groups[0][0] == 2:
        if groups[1][0] == 2:
            a, b = groups[0][1], groups[1][1]
            return _value(2, [a, b, max(r for r in ranks if r not in (a, b))])
        return _value(1, [groups[0][1]] + [r for r in ranks if r != groups[0][1]][:3])
    return _value(0, ranks[:5])


_rank_cache = {}


def strength(cards):
    """5~7 张牌的最大牌力，数值越大越强。电脑模拟时会大量调用，所以按点数组合缓存。"""
    suits = [c[1] for c in cards]
    for s in 'shdc':
        if suits.count(s) >= 5:
            suited = sorted((RANK[c] for c in cards if c[1] == s), reverse=True)
            hi = _straight(suited)
            if hi:
                return _value(9 if hi == 14 else 8, range(hi, hi - 5, -1))
            return max(_value(5, suited[:5]), _by_ranks(sorted((RANK[c] for c in cards), reverse=True)))
    key = tuple(sorted([RANK[c] for c in cards], reverse=True))
    v = _rank_cache.get(key)
    if v is None:
        v = _rank_cache[key] = _by_ranks(key)
    return v


def evaluate(cards):
    """返回最大牌型的数值、名称和组成它的 5 张牌。"""
    value = strength(cards)
    best = next(list(five) for five in combinations(cards, 5) if strength(five) == value)
    return {'value': value, 'name': HAND_NAMES[value // 15 ** 5], 'cards': best}


# ---- 戏剧化模式 ----
DRAMA_CHANCE = 1 / 5                         # 开启后每局有多大概率提高牌型；不告诉玩家是哪一局
DRAMA_SCORE = [0, 0, 1, 3, 5, 6, 10, 20, 35, 50]     # 与 HAND_NAMES 对应


def drama_score(deck, n):
    """n 人局打到河牌时的精彩程度。只看全桌牌型，不看是谁拿到，因此对每个座位都公平。"""
    top = deck[::-1]
    board = top[2 * n + 1:2 * n + 4] + [top[2 * n + 5], top[2 * n + 7]]      # 跳过三张烧牌
    common = strength(board) // 15 ** 5
    cats = sorted((strength([top[i], top[i + n]] + board) // 15 ** 5 for i in range(n)), reverse=True)
    # 公共牌自带的牌型人人都有，不算精彩；第二大的牌型权重更高，鼓励大牌对撞
    scores = [DRAMA_SCORE[c] if c > common else 0 for c in cats]
    return scores[0] + 1.5 * scores[1]


def dramatic_deck(make_deck, n):
    """洗出多副牌，挑最精彩的一副。人越多本来就越容易出大牌，所以挑得越少。"""
    return max((make_deck() for _ in range(max(5, 13 - n))), key=lambda deck: drama_score(deck, n))


# ---- 鱿鱼模式 ----
def squid_worth(count):
    """拿到 count 只鱿鱼共值几份罚金：第一只 1 份，第二只 2 份，第三只起每只 4 份。"""
    return 2 ** count - 1 if count <= 3 else 7 + 4 * (count - 3)


def squid_unit(config, chips=0):
    """每份罚金：初始筹码的 3%；自己的筹码更多时按自己的 3%，让筹码多的人也输得疼。取小盲的整数倍。"""
    raw = max(config['stack'], chips) * 0.03
    return max(1, round(raw / config['sb']) * config['sb'] or round(raw))


# ---- 牌局 ----
class Player:
    def __init__(self, name, seat, stack, bot=False):
        self.id = str(uuid.uuid4())
        self.name, self.seat, self.bot = name, seat, bot
        self.chips = self.buy_in = self.start_chips = stack
        self.connected, self.sit_out, self.leaving = True, False, False
        self.timeouts = 0
        self.advice = False              # 是否开启数学指导
        self.faced = self.folds = 0      # 翻牌后面对下注的次数、其中弃牌的次数
        self.reset()

    def reset(self):
        self.in_hand = self.folded = self.all_in = self.shown = False
        self.hole = []
        self.bet = self.total = 0        # 本条街、本局已投入
        self.acted_at = None             # 上次行动时的最高下注额
        self.last = ''
        self.entered = False             # 翻牌前是否主动入池
        self.pf_raises = self.aggression = 0


class Game:
    def __init__(self, config=None, make_deck=new_deck, log=lambda text: None):
        self.config = {'sb': 10, 'bb': 20, 'stack': 2000, 'seconds': 30, 'drama': False, 'squid': False, **(config or {})}
        self.make_deck, self.log = make_deck, log
        self.players = []                # 按加入顺序
        self.hand_no = 0
        self.button = -1
        self.squid = None                # 本轮鱿鱼：{'unit', 'counts': {玩家 id: 只数}, 'done'}
        self.seq = 0                     # 每次轮到新玩家或进入新等待阶段时递增，供计时器判断
        self.reset_table()

    def reset_table(self):
        self.phase = 'idle'
        self.wait = None                 # None | 'street'（等待发下一条街）| 'hand'（等待下一局）
        self.turn = None                 # 当前行动玩家 id
        self.board = []
        self.runout = False
        self.result = None
        self.current_bet = 0
        self.min_raise = self.config['bb']
        self.raises = 0                  # 本条街的下注/加注次数
        self.sb_id = self.bb_id = None
        for p in self.players:
            p.reset()

    # ---- 玩家管理 ----
    def get(self, pid):
        return next((p for p in self.players if p.id == pid), None)

    def after(self, seat, players):
        """从 seat 的下一位开始顺时针排列。"""
        return sorted(players, key=lambda p: (p.seat - seat - 1) % MAX_SEATS)

    def join(self, name, bot=False):
        name = ' '.join(str(name or '').split())[:12].strip()
        if not name:
            raise GameError('请输入昵称')
        if any(not p.leaving and p.name == name for p in self.players):
            raise GameError('这个昵称已经有人用了')
        taken = {p.seat for p in self.players}
        seat = next((i for i in range(MAX_SEATS) if i not in taken), None)
        if seat is None:
            raise GameError('座位已满（最多 9 人）')
        p = Player(name, seat, self.config['stack'], bot)
        self.players.append(p)
        self.log(f"{'电脑 ' if bot else ''}{name} 入座")
        return p

    def leave(self, pid):
        p = self.get(pid)
        if not p or p.leaving:
            return
        p.leaving = True
        self.log(f'{p.name} 离开了牌桌')
        if self.phase == 'idle' or not p.in_hand:
            self.players.remove(p)
            return
        # 已全下的玩家离开后手牌仍参与比牌，其余情况视为弃牌
        if self.wait != 'hand' and not p.folded and not p.all_in:
            was_turn = self.turn == p.id
            p.folded, p.last = True, '弃牌'
            self.progress(p.seat if was_turn else None)

    def rebuy(self, pid):
        p = self.get(pid)
        if not p:
            return
        if p.chips > 0 or (p.in_hand and not p.folded and self.wait != 'hand'):
            raise GameError('筹码输光后才能补充')
        p.chips += self.config['stack']
        p.buy_in += self.config['stack']
        p.sit_out = False
        self.log(f"{p.name} 补充了 {self.config['stack']} 筹码")

    def set_config(self, c):
        def integer(key, lo, hi, label):
            v = c.get(key)
            if type(v) is not int or not lo <= v <= hi:
                raise GameError(f'{label}应为 {lo}~{hi} 的整数')
            return v
        sb = integer('sb', 1, 100000, '小盲')
        bb = integer('bb', sb, 200000, '大盲')
        stack = integer('stack', bb * 2, 10000000, '初始筹码')
        seconds = integer('seconds', 10, 300, '思考时间')
        if self.phase != 'idle':
            raise GameError('请先暂停，等本局结束后再改设置')
        drama = c.get('drama') is True
        self.config = {'sb': sb, 'bb': bb, 'stack': stack, 'seconds': seconds, 'drama': drama, 'squid': c.get('squid') is True}
        if not self.config['squid']:
            self.squid = None
        if self.hand_no == 0:
            for p in self.players:
                p.chips = p.buy_in = stack
        self.log(f'设置：盲注 {sb}/{bb}，筹码 {stack}，思考 {seconds} 秒' + ('，戏剧化模式' if drama else '')
                 + (f'，鱿鱼模式（每份罚金 {squid_unit(self.config)} 起）' if self.config['squid'] else ''))

    # ---- 牌局流程 ----
    def abort(self):
        """立即终止本局：未分出胜负时退回所有人已投入的筹码。"""
        for p in self.players:
            p.chips += p.total           # 已经比完牌的局 total 为 0
        self.players = [p for p in self.players if not p.leaving]
        self.reset_table()
        self.seq += 1

    def eligible(self):
        return [p for p in self.players if p.chips > 0 and p.connected and not p.sit_out and not p.leaving]

    def live(self):
        return [p for p in self.players if p.in_hand and not p.folded]

    def actors(self):
        return [p for p in self.live() if not p.all_in]

    def pot(self):
        return sum(p.total for p in self.players)

    # ---- 鱿鱼 ----
    def squid_left(self):
        """还没发出的鱿鱼。总数比参加人数少一只，所以至少有一人拿不到。"""
        counts = self.squid['counts']
        return max(0, len(counts) - 1 - sum(counts.values()))

    def squid_prune(self):
        """离开的人退出本轮，他的鱿鱼作废。"""
        here = {p.id for p in self.players if not p.leaving}
        self.squid['counts'] = {pid: n for pid, n in self.squid['counts'].items() if pid in here}

    def squid_prepare(self):
        """发牌前调用：需要时开始新一轮。中途入座的人从下一轮开始参加。"""
        if not self.config['squid']:
            return
        if self.squid and not self.squid['done']:
            self.squid_prune()
            if len(self.squid['counts']) >= 2:
                if self.squid_left():
                    return
                self.squid_settle()      # 有人离开后，剩下的鱿鱼已经发完
        self.squid = {'unit': squid_unit(self.config), 'counts': {p.id: 0 for p in self.eligible()}, 'done': False}
        if len(self.squid['counts']) >= 2:
            self.log(f"新一轮鱿鱼：共 {self.squid_left()} 只，每份罚金 {self.squid['unit']} 起")

    def squid_award(self, winners):
        """独自赢下主池的人拿一只鱿鱼，平分不算；发完就结算。"""
        if not self.squid or self.squid['done']:
            return None
        self.squid_prune()
        counts, out = self.squid['counts'], {'winner': None, 'settle': None}
        if self.squid_left() and len(winners) == 1 and winners[0].id in counts:
            p = winners[0]
            counts[p.id] += 1
            out['winner'] = p.name
            self.log(f'{p.name} 拿到一只鱿鱼（共 {counts[p.id]} 只），还剩 {self.squid_left()} 只')
        if len(counts) >= 2 and not self.squid_left():
            out['settle'] = self.squid_settle()
        return out

    def squid_settle(self):
        """每个没有鱿鱼的人，按各人的鱿鱼和自己的筹码量向他们赔付；最多赔掉一半筹码，按比例分。"""
        self.squid['done'] = True
        counts = self.squid['counts']
        holders = [(self.get(pid), squid_worth(n)) for pid, n in counts.items() if n]
        shares, losers = sum(w for _, w in holders), []
        for p in [self.get(pid) for pid, n in counts.items() if not n]:
            owed = shares * squid_unit(self.config, p.chips)
            paid = min(p.chips // 2, owed)
            p.chips -= paid
            rest, weight = paid, shares
            for h, w in holders:
                n = rest * w // weight
                h.chips += n
                rest, weight = rest - n, weight - w
            losers.append({'name': p.name, 'paid': paid})
            self.log(f'鱿鱼结算：{p.name} 没有鱿鱼，赔付 {paid}' + ('（一半筹码封顶）' if paid < owed else ''))
        return losers

    def squid_value(self, pid):
        """估算赢下本局拿到鱿鱼值多少筹码，供电脑和数学指导使用；只用公开信息。"""
        s = self.squid
        if not s or s['done'] or pid not in s['counts'] or not self.squid_left():
            return 0
        counts, left, n = s['counts'], self.squid_left(), len(s['counts'])
        mine = counts[pid]

        def unit(i):                                         # 某人现在每份要赔多少
            p = self.get(i)
            return squid_unit(self.config, p.chips + p.total) if p else 0
        empty = sum(unit(i) for i, c in counts.items() if i != pid and c == 0)
        stay = (1 - 1 / n) ** (left - 1)                     # 现在没有鱿鱼的人到最后仍没有的概率
        gain = (squid_worth(mine + 1) - squid_worth(mine)) * empty * stay                      # 多收的罚金
        if mine == 0:                                        # 免掉的罚金；没发完的每只约按 1.5 份计
            me = self.get(pid)
            owed = unit(pid) * (sum(map(squid_worth, counts.values())) + (left - 1) * 1.5 + 1)
            gain += stay * min(owed, (me.chips + me.total) / 2)
        return round(gain)

    def start_hand(self):
        if self.phase == 'idle' and len(self.eligible()) >= 2:
            self.squid_prepare()
        players = self.eligible()
        if self.phase != 'idle' or len(players) < 2:
            return False
        self.reset_table()
        self.hand_no += 1
        drama = self.config['drama'] and random.random() < DRAMA_CHANCE
        self.deck = dramatic_deck(self.make_deck, len(players)) if drama else self.make_deck()
        self.button = self.after(self.button, players)[0].seat
        ring = self.after(self.button, players)      # 小盲在首位，庄家在末位
        for p in players:
            p.in_hand, p.start_chips = True, p.chips
        for _ in range(2):
            for p in ring:
                p.hole.append(self.deck.pop())
        # 两人对局时庄家为小盲
        sb, bb = (ring[1], ring[0]) if len(players) == 2 else ring[:2]
        self.phase = 'preflop'
        self.log(f'—— 第 {self.hand_no} 局 ——')
        self.put(sb, self.config['sb'])
        self.put(bb, self.config['bb'])
        sb.last = '全下' if sb.all_in else '小盲'
        bb.last = '全下' if bb.all_in else '大盲'
        self.sb_id, self.bb_id = sb.id, bb.id
        self.current_bet = self.min_raise = self.config['bb']
        self.progress(bb.seat)
        return True

    def put(self, p, amount):
        amount = min(amount, p.chips)
        p.chips -= amount
        p.bet += amount
        p.total += amount
        if p.chips == 0:
            p.all_in = True
        return amount

    def legal(self, pid):
        """当前玩家可做的操作；没轮到时返回 None。"""
        if pid is None or self.turn != pid:
            return None
        p = self.get(pid)
        to_call = min(self.current_bet - p.bet, p.chips)
        most = p.bet + p.chips
        # 不足额的全下不会让已行动过的玩家重新获得加注权
        reopened = p.acted_at is None or self.current_bet - p.acted_at >= self.min_raise
        return {'toCall': to_call, 'canCheck': to_call == 0,
                'canRaise': reopened and most > self.current_bet and len(self.actors()) > 1,
                'minTo': min(self.current_bet + self.min_raise, most), 'maxTo': most}

    def act(self, pid, action, amount=None):
        p, rules = self.get(pid), self.legal(pid)
        if not rules:
            raise GameError('还没轮到你')
        preflop = self.phase == 'preflop'
        faced = not preflop and rules['toCall'] > 0
        if action == 'fold':
            p.folded, p.last = True, '弃牌'
        elif action == 'check':
            if not rules['canCheck']:
                raise GameError('现在不能过牌')
            p.last = '过牌'
        elif action == 'call':
            if rules['canCheck']:
                raise GameError('无需跟注')
            n = self.put(p, rules['toCall'])
            p.last = f"{'全下' if p.all_in else '跟注'} {n}"
        elif action == 'raise':
            if not rules['canRaise']:
                raise GameError('现在不能加注')
            if type(amount) is not int or not rules['minTo'] <= amount <= rules['maxTo']:
                raise GameError(f"下注额应在 {rules['minTo'] - p.bet}~{rules['maxTo'] - p.bet} 之间")
            verb = '下注' if self.current_bet == 0 else '加注'
            size = amount - self.current_bet
            n = self.put(p, amount - p.bet)
            self.min_raise = max(self.min_raise, size)
            self.current_bet = amount
            self.raises += 1
            if preflop:
                p.pf_raises += 1
            else:
                p.aggression += 1
            p.last = f"{'全下' if p.all_in else verb} {n}"         # 显示这次拿出的筹码，不是加注后的总额
        else:
            raise GameError('未知操作')
        if faced:
            p.faced += 1
            p.folds += action == 'fold'
        if preflop and action in ('call', 'raise'):
            p.entered = True
        p.acted_at = self.current_bet
        self.log(f'{p.name} {p.last}')
        self.progress(p.seat)

    def progress(self, seat):
        """检查本局/本街是否结束，否则轮到下一位。seat 为 None 表示保持当前行动者。"""
        live = self.live()
        if len(live) == 1:
            self.finish([[0, live]], False)
            return
        if self.wait:
            return
        actors = self.actors()
        need = [p for p in actors if p.acted_at is None or p.bet < self.current_bet]
        if len(actors) == 1 and actors[0].bet >= max(p.bet for p in live if p is not actors[0]):
            need = []
        if need:
            if seat is not None:
                self.turn = self.after(seat, need)[0].id
                self.seq += 1
            return
        self.turn = None
        self.refund()
        self.wait = 'street'
        self.seq += 1
        if len(self.actors()) <= 1:
            self.runout = True
            for p in live:
                p.shown = True

    def refund(self):
        """退回没有人跟的那部分下注。"""
        a, b = sorted((p for p in self.players if p.in_hand), key=lambda p: -p.total)[:2]
        extra = a.total - b.total
        if extra > 0:
            a.total -= extra
            a.bet = max(0, a.bet - extra)
            a.chips += extra
            a.all_in = False

    def advance(self):
        """等待结束后由外部调用：发下一条街 / 比牌 / 清桌。"""
        if self.wait == 'hand':
            self.players = [p for p in self.players if not p.leaving]
            self.reset_table()
            self.seq += 1
            return
        if self.wait != 'street':
            return
        self.wait = None
        if self.phase == 'river':
            self.finish(self.build_pots(), True)
            return
        for p in self.players:
            p.bet, p.acted_at = 0, None
            if p.in_hand and not p.folded and not p.all_in:
                p.last = ''
        self.current_bet = self.raises = 0
        self.min_raise = self.config['bb']
        self.phase = STREETS[STREETS.index(self.phase) + 1]
        self.deck.pop()                  # 烧牌
        for _ in range(3 if self.phase == 'flop' else 1):
            self.board.append(self.deck.pop())
        self.log(f"{STREET_NAMES[self.phase]}：{' '.join(map(pretty, self.board))}")
        if self.runout:
            self.wait = 'street'
            self.seq += 1
        else:
            self.progress(self.button)

    def build_pots(self):
        """主池与边池：[[金额, 有资格的玩家], ...]"""
        live, pots, prev = self.live(), [], 0
        for level in sorted({p.total for p in live}):
            amount = sum(max(0, min(p.total, level) - prev) for p in self.players)
            pots.append([amount, [p for p in live if p.total >= level]])
            prev = level
        # 中途离开者可能投入得比所有在局者都多，余额并入最后一个池
        pots[-1][0] += self.pot() - sum(amount for amount, _ in pots)
        return pots

    def finish(self, pots, showdown):
        self.turn = None
        if not showdown:
            self.refund()
            pots[0][0] = self.pot()
        hands = {}
        if showdown:
            for p in self.after(self.button, self.live()):
                p.shown = True
                hands[p.id] = evaluate(p.hole + self.board)
                self.log_hand(p)
        won, main = {}, None
        for amount, winners in pots:
            if showdown:
                top = max(hands[p.id]['value'] for p in winners)
                winners = [p for p in winners if hands[p.id]['value'] == top]
            main = main or winners
            share, odd = divmod(amount, len(winners))
            for i, p in enumerate(self.after(self.button, winners)):     # 零头从庄家左手边开始分
                n = share + (i < odd)
                p.chips += n
                won[p.id] = won.get(p.id, 0) + n
        winners = []
        for pid, amount in won.items():
            h, p = hands.get(pid), self.get(pid)
            self.log(f"{p.name} 赢得 {amount}" + (f"（{h['name']}）" if h else ''))
            winners.append({'id': pid, 'name': p.name, 'amount': amount, 'hand': h['name'] if h else None, 'cards': h['cards'] if h else []})
        self.result = {'showdown': showdown, 'pot': self.pot(), 'winners': winners, 'hands': {pid: h['name'] for pid, h in hands.items()},
                       'squid': self.squid_award(main)}
        for p in self.players:
            p.bet = p.total = 0
        self.wait = 'hand'
        self.seq += 1

    def show(self, pid):
        p = self.get(pid)
        if not p or self.wait != 'hand' or not p.in_hand:
            raise GameError('现在不能亮牌')
        if not p.shown:
            self.log_hand(p)
        p.shown = True

    def log_hand(self, p):
        """记录亮出的底牌；公共牌已发时附上牌型和组成它的五张牌。"""
        text = f"{p.name} 亮牌 {' '.join(map(pretty, p.hole))}"
        if len(self.board) >= 3:
            h = evaluate(p.hole + self.board)
            ranks = [RANK[c] for c in h['cards']]
            five = sorted(h['cards'], key=lambda c: (ranks.count(RANK[c]), RANK[c]), reverse=True)     # 成对的排在前面
            text += f"，{h['name']}（{' '.join(map(pretty, five))}）"
        self.log(text)

    # ---- 对外的局面 ----
    def view(self, pid):
        """生成发给某位玩家的局面，不含其他人未亮出的底牌。"""
        me = self.get(pid)
        my_hand = None
        if me and me.in_hand and len(self.board) >= 3:       # 弃牌后仍显示给自己看
            my_hand = HAND_NAMES[strength(me.hole + self.board) // 15 ** 5]
        return {
            'config': self.config, 'handNo': self.hand_no, 'phase': self.phase, 'wait': self.wait, 'turn': self.turn,
            'board': self.board, 'pot': self.result['pot'] if self.result else self.pot(), 'currentBet': self.current_bet,
            'result': self.result, 'runout': self.runout, 'me': me.id if me else None, 'legal': self.legal(pid) if me else None,
            'myHand': my_hand,
            'squid': self.squid and {'unit': self.squid['unit'], 'left': self.squid_left(), 'total': len(self.squid['counts']) - 1},
            'players': [{
                'id': p.id, 'name': p.name, 'seat': p.seat, 'chips': p.chips, 'net': p.chips + p.total - p.buy_in,
                'bot': p.bot, 'connected': p.connected, 'sitOut': p.sit_out, 'leaving': p.leaving,
                'inHand': p.in_hand, 'folded': p.folded, 'allIn': p.all_in, 'bet': p.bet, 'total': p.total, 'last': p.last,
                'hole': (p.hole if p.shown or p is me else ['', '']) if p.in_hand else [], 'shown': p.shown,
                'squids': self.squid['counts'].get(p.id) if self.squid else None,      # None 表示没有参加本轮
                'button': self.phase != 'idle' and p.seat == self.button,
                'blind': 'SB' if p.id == self.sb_id else 'BB' if p.id == self.bb_id else '',
            } for p in sorted(self.players, key=lambda p: p.seat)],
        }

    def bot_view(self, pid):
        """给电脑玩家的局面：与真人看到的相同，另附从公开行动统计出的数据。"""
        v = self.view(pid)
        v['raises'] = self.raises
        v['squidValue'] = self.squid_value(pid)
        for d in v['players']:
            p = self.get(d['id'])
            d.update(entered=p.entered, pfRaises=p.pf_raises, aggression=p.aggression, faced=p.faced, folds=p.folds)
        return v
