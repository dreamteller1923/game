"""数学指导：只用概率和期望值给建议，不分析对手的打法，也不使用任何隐藏信息。

胜率：把看不见的底牌当作完全随机，模拟发完剩余的牌（河牌圈只剩一名对手时逐一枚举，结果精确）。
跟注：胜率高于底池赔率时，期望收益为正。
下注：假设对手按“最低防守频率”应对，即下注越大，只用越强的牌跟注，让纯诈唬恰好不赚不赔。
期望收益按“这次行动之后不再下注，直接比牌”估算，弃牌记为 0。
"""
import random
from bisect import bisect_left, bisect_right
from itertools import combinations

from bot import PERCENTILE
from engine import DECK, strength

SIZES = (1 / 3, 1 / 2, 3 / 4, 1)       # 参考的下注额占底池的比例；更大的下注波动太大，不作建议


def _ranker(board, deck):
    """返回一个函数：某手底牌目前强于百分之多少的随机底牌（0~1）。"""
    if not board:
        return lambda h: 1 - PERCENTILE[h[0], h[1]]
    every = sorted(strength([a, b] + board) for a, b in combinations(deck, 2))
    return lambda h: (lambda v: (bisect_left(every, v) + bisect_right(every, v)) / 2 / len(every))(strength(list(h) + board))


def _sample(hole, board, opponents, with_rank):
    """抽样出 [(我的牌力, [(对手牌力, 对手底牌的相对强度), ...]), ...]"""
    known = [p['hole'] if p['hole'] and p['hole'][0] else None for p in opponents]     # 全下后亮出的牌
    used = set(hole + board + [c for h in known if h for c in h])
    deck = [c for c in DECK if c not in used]
    rank = _ranker(board, deck) if with_rank else lambda h: 0
    missing = 5 - len(board)
    if missing == 0 and len(opponents) == 1:
        mine = strength(hole + board)
        hands = [known[0]] if known[0] else combinations(deck, 2)
        return [(mine, [(strength(list(h) + board), rank(h))]) for h in hands]
    # 同一局面用同一个种子，刷新时数字不会跳动
    rnd = random.Random(''.join(hole + board) + str(len(opponents)))
    need = missing + 2 * known.count(None)
    result = []
    for _ in range(2500 if len(opponents) <= 2 else 1500):
        drawn = rnd.sample(deck, need)
        full = board + drawn[:missing]
        i, rivals = missing, []
        for h in known:
            if h is None:
                h = drawn[i:i + 2]
                i += 2
            rivals.append((strength(h + full), rank(h)))
        result.append((strength(hole + full), rivals))
    return result


def _share(mine, values):
    """比牌时分到底池的比例；平分时按人数均分。"""
    ties = 1
    for v in values:
        if v > mine:
            return 0
        ties += v == mine
    return 1 / ties


def _bet_value(samples, to, view, me, opponents):
    """加注到 to 的期望收益。"""
    pot, paid = view['pot'], to - me['bet']
    prize = view.get('squidValue', 0)          # 独赢才拿得到鱿鱼
    active = sum(not p['allIn'] for p in opponents)
    # 所有人都弃牌的概率恰为 下注/(底池+下注)，平摊到每名对手
    threshold = (paid / (pot + paid)) ** (1 / active)
    total = 0
    for mine, rivals in samples:
        added, level, values = 0, 0, []
        for p, (v, q) in zip(opponents, rivals):
            if p['allIn']:
                cost = 0
            elif q >= threshold:
                cost = min(to - p['bet'], p['chips'])
            else:
                continue
            added += cost
            level = max(level, p['bet'] + cost)
            values.append(v)
        if not values:
            total += pot + prize
            continue
        risk = paid - max(0, to - level)       # 没人跟的部分会退回
        share = _share(mine, values)
        total += share * (pot + risk + added) + (prize if share == 1 else 0) - risk
    return total / len(samples)


def advise(view):
    """view 来自 Game.bot_view()。返回胜率；轮到自己时附带建议。不在牌局中则返回 None。"""
    me = next((p for p in view['players'] if p['id'] == view['me']), None)
    if not me or not me['inHand'] or me['folded'] or view['result']:
        return None
    opponents = [p for p in view['players'] if p['inHand'] and not p['folded'] and p is not me]
    rules = view['legal']
    samples = _sample(me['hole'], view['board'], opponents, bool(rules and rules['canRaise']))
    win = sum(_share(mine, [v for v, _ in rivals]) for mine, rivals in samples) / len(samples)
    fair = 1 / (len(opponents) + 1)
    out = {'win': win, 'fair': fair, 'opponents': len(opponents), 'action': None}
    if not rules:
        return out

    call = rules['toCall']
    # 自己筹码不够时，只能赢得与自己投入相当的那部分
    reach = me['total'] + call
    final = sum(min(p['total'], reach) for p in view['players'] if p is not me) + reach
    prize = view.get('squidValue', 0)          # 鱿鱼模式下，赢这局另外值多少筹码
    final += prize
    passive = win * final - call
    out['odds'] = call / final if call else 0
    if rules['canCheck']:
        action, value = 'check', passive
    else:
        action, value = ('call', passive) if passive >= 0 else ('fold', 0)
    out.update(action=action, value=value, passive=passive, squid=prize)

    # 只在胜率高于平均水平时建议主动下注，不建议诈唬
    if rules['canRaise'] and win > fair:
        pool = view['pot'] + call
        most = min(rules['maxTo'], max(p['bet'] + p['chips'] for p in opponents if not p['allIn']))
        unit = view['config']['sb']
        targets = {round((view['currentBet'] + f * pool) / unit) * unit for f in SIZES} | {rules['minTo']}
        if most - me['bet'] <= 1.5 * pool:
            targets.add(most)
        targets = {max(rules['minTo'], min(most, t)) for t in targets}
        best, to = max((_bet_value(samples, t, view, me, opponents), -t) for t in targets)
        if best > max(value, 0) + 0.01 * view['pot']:       # 差距太小时宁可少冒险
            out.update(action='raise', amount=-to, value=best)
    return out
