# coding=utf-8
"""Q8：按生产真实仓位函数 _sized_weights 模拟，扫 只数 × 门槛 × 选券规则

前面所有格子用的都是等权，但线上是"核心 MAX_ORDERS=4 只等权吃满 + 第 5 名起每只 2% 卫星，
总量归一到 90%"。两者是不同的组合，必须按真实口径重算才能决定 ORDERS 取几。
"""
from __future__ import print_function

import numpy as np

from bt_gap_pool import build
import bt_gap_pool as Q

MAX_ORDERS = 4
W_SAT = 0.02
MAX_W_SINGLE = 0.35
WEIGHT = 0.15


def sized_weights(n):
    """逐位复刻 main.py 的 _sized_weights（base=WEIGHT 分支）"""
    if n <= 0:
        return []
    n_core = min(n, MAX_ORDERS)
    ws = [MAX_W_SINGLE] * n_core + [W_SAT] * (n - n_core)
    tot = sum(ws)
    if tot > Q.CAP:
        k = Q.CAP / tot * (1.0 - 1e-9)
        ws = [w * k for w in ws]
    return ws


def daily(t, gap_hi, n_orders, method):
    out = {}
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= Q.GAP_LO * 100) & (g['gap'] <= gap_hi) &
              (g['amt20'] >= Q.AMT20_MIN) & (g['prev'] >= Q.P_MIN) & (g['prev'] <= Q.P_MAX) &
              (g['ret1'] >= Q.RET1_FLOOR * 100)]
        if not len(c):
            out[day] = 0.0
            continue
        if method == 'gap':
            sub = c.sort_values('gap').head(n_orders)
        else:
            sc = Q.W_GAP * Q.zs(-c['gap']) + Q.W_MOM * Q.zs(c['mom5']) + Q.W_AMT * Q.zs(c['amt20'])
            sub = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        w = np.array(sized_weights(len(sub)))
        out[day] = float((sub['net'].values * w).sum()) / 100.0
    return out


def stat(v):
    v = np.array(v)
    mu, sd = v.mean(), v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    return mu, mu * 244, mu / (sd / np.sqrt(len(v))), (v > 0).mean() * 100, dd


def main():
    t = build()
    days = sorted(t['date'].unique())
    print('%-9s %-6s %-9s %10s %9s %7s %7s %8s' %
          ('门槛', '只数', '选券', '日均', '年化', 't', '胜率', '回撤'))
    res = {}
    for gap_hi in [-0.4, -0.7]:
        for n in [4, 5, 6]:
            for method in ['gap', 'score']:
                ser = daily(t, gap_hi, n, method)
                v = [ser[d] for d in days]
                mu, ann, tv, wr, dd = stat(v)
                res[(gap_hi, n, method)] = v
                tag = '纯深度(现行)' if method == 'gap' else '复合分'
                if gap_hi == -0.4 and n == 6 and method == 'gap':
                    tag += ' ←生产'
                print('%-9s %-6d %-9s %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%%'
                      % ('%.1f%%' % gap_hi, n, tag, mu, ann, tv, wr, dd))
        print()

    cur = np.array(res[(-0.4, 6, 'gap')])
    print('%-28s %10s %8s %7s %7s' % ('方案', '日均', '提升', '逐日赢', 't'))
    for k in [(-0.7, 4, 'score'), (-0.7, 5, 'score'), (-0.7, 6, 'score'),
              (-0.4, 4, 'score'), (-0.7, 4, 'gap'), (-0.7, 5, 'gap')]:
        v = np.array(res[k])
        d = v - cur
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('%-28s %+9.4f%% %+7.1f%% %6.1f%% %+7.2f'
              % ('%.1f%%×%d只 %s' % (k[0], k[1], '复合分' if k[2] == 'score' else '纯深度'),
                 v.mean(), (v.mean() / cur.mean() - 1) * 100, (d > 0).mean() * 100, tv))


if __name__ == '__main__':
    main()