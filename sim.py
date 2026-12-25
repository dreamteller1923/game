"""全电脑对局模拟：检查规则不变量，并量化座位优势与扶弱力度。用法: sim.py 局数 人数"""
import sys, random
from multiprocessing import Pool
import engine, bot
from engine import Game, BOARD

def play(a):
    k, n, aid, sb = a
    g = Game.new([dict(id=str(i), name=f'P{i}', bot=True) for i in range(n)], 60, aid, 0, f'sim-{k}', sb)
    now = 0; weak = None; bust = 0; steps = 0
    while g.s['phase'] != 'over':
        steps += 1; assert steps < 60000, 'stuck'
        i = bot.actor(g)
        if i is None:
            x = g.s['auc']; c = [j for j in g.alive() if j not in x['passed'] and j != x['lead']]
            i = random.Random(steps + k).choice(c)
        t0 = g.s['turn']; r0 = g.s['round']; bot.step(g, i, now)
        if g.s['turn'] != t0: now += 15        # 假设每回合约 15 秒
        assert all(p['cash'] >= 0 for p in g.s['ps'])
        for t, r in enumerate(g.s['pr']):
            if r: assert 0 <= r['h'] <= 5 and not (r['h'] and (r['m'] or not g.full(r['o'], BOARD[t]['g']))) and (r['o'] < 0 or not g.P(r['o'])['out'])
        if g.s['round'] == 10 and r0 == 9 and len(g.alive()) == n: weak = min(range(n), key=g.net)
    s = g.s
    return s['over']['win'], weak, s['round'], sum(p['out'] for p in s['ps']), sum(p['st']['aid'] for p in s['ps']), sum(p['st']['trade'] for p in s['ps'])/2, now/60, (s['ps'][weak]['rank'] if weak is not None else None)

if __name__ == '__main__':
    N, n = int(sys.argv[1]), int(sys.argv[2])
    with Pool(8) as pool:
        for aid, sb in [(0, 0), (1, 0), (1, 10), (1, 20), (2, 10)]:
            R = pool.map(play, [(k, n, aid, sb) for k in range(N)], 50)
            seat = [round(100*sum(r[0] == i for r in R)/N, 1) for i in range(n)]
            W = [r for r in R if r[1] is not None]; m = lambda j: sum(r[j] for r in R)/N
            print(f'扶弱{aid} 座位补偿{sb}: 各座位胜率%{seat} 第10轮最弱者胜率 {100*sum(r[0]==r[1] for r in W)/len(W):.1f}% 其平均名次 {sum(r[7] for r in W)/len(W):.2f}'
                  f' | 轮数{m(2):.0f} 破产{m(3):.2f} 扶弱金额{m(4):.0f} 成交{m(5):.1f} 时长{m(6):.0f}分')
