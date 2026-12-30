"""全电脑对局模拟：检查规则不变量，并量化座位公平与出局情况。用法: sim.py 局数 人数 [地图 std|big|auto]"""
import os, random, sys
from multiprocessing import Pool
import bot
from engine import Game

def play(a):
    k, n, mp, aid, sb, re = a
    g = Game.new([dict(id=str(i), name=f'P{i}', bot=True) for i in range(n)], 60, aid, 0, f'sim-{k}', sb, mp, re)
    now = 0; weak = None; first = None; steps = 0
    while g.s['phase'] != 'over':
        steps += 1; assert steps < 60000, 'stuck'
        i = bot.actor(g)
        if i is None:
            x = g.s['auc']; c = [j for j in g.alive() if j not in x['passed'] and j != x['lead']]
            i = random.Random(steps + k).choice(c)
        t0 = g.s['turn']; r0 = g.s['round']; bot.step(g, i, now)
        if g.s['turn'] != t0: now += 15        # 假设每回合约 15 秒
        assert all(p['cash'] >= 0 for p in g.s['ps']) and g.s['pool'] >= 0
        for t, r in enumerate(g.s['pr']):
            if r: assert 0 <= r['h'] <= 5 and not (r['h'] and (r['m'] or not g.full(r['o'], g.B[t]['g']))) and (r['o'] < 0 or not g.P(r['o'])['out'])
        if first is None and any(p['out'] for p in g.s['ps']): first = now / 60
        if g.s['round'] == 10 and r0 == 9 and len(g.alive()) == n: weak = min(range(n), key=g.net)
    s = g.s
    return dict(win=s['over']['win'], weak=weak, out=sum(p['out'] for p in s['ps']), first=first if first is not None else now/60,
                min=now/60, round=s['round'], trade=sum(p['st']['trade'] for p in s['ps'])/2)

def report(pool, N, n, mp, aid, sb, re):
    R = pool.map(play, [(k, n, mp, aid, sb, re) for k in range(N)], 25); avg = lambda j: sum(r[j] for r in R) / N
    W = [r for r in R if r['weak'] is not None]
    seat = [round(100 * sum(r['win'] == i for r in R) / N, 1) for i in range(n)]
    print(f"{n}人 {mp} 扶弱{aid} 座位补偿{'默认' if sb is None else sb} 再起{re}: 座位胜率%{seat} 第10轮垫底者最终胜率 {100*sum(r['win']==r['weak'] for r in W)/max(1,len(W)):.1f}%"
          f" | 出局{avg('out'):.2f} 首位出局{avg('first'):.0f}分 时长{avg('min'):.0f}分 轮数{avg('round'):.0f} 成交{avg('trade'):.1f}", flush=True)

if __name__ == '__main__':
    N, n = int(sys.argv[1]), int(sys.argv[2]); mp = sys.argv[3] if len(sys.argv) > 3 else 'auto'
    with Pool(os.cpu_count()) as pool:
        for aid, sb, re in [(1, 0, 0), (1, 0, 1), (1, None, 1), (0, None, 1), (2, None, 1)]: report(pool, N, n, mp, aid, sb, re)
