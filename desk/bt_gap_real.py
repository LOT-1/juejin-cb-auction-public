# coding=utf-8
"""Z2 段：按线上真实分仓公式重新定标只数

v20.1 复盘发现：_sized_weights（核心4+2%卫星）从未被调用，_plan 里真实执行的是
    n = min(nav*0.9//SMALL_ORDER, ORDERS)
    w = min(MAX_EXPOSURE / len(picks), MAX_W_SINGLE)      # 等权
也就是说线上从来没有核心/卫星结构。之前所有基于该结构的推导（Q8/Q9）作废。

本脚本用真实公式重扫只数与门槛，并把逐日差异的 t 一并给出。
"""
from __future__ import print_function

import numpy as np

from bt_gap_pool import build
import bt_gap_pool as Q

CAP = 0.90
W_MAX = 0.45          # v20.1 现行单票上限
FEE_BP = 2.0
SLIP_BP = 8.0


def weights(n):
    if n <= 0:
        return np.array([])
    return np.full(n, min(CAP / n, W_MAX))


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
        w = weights(len(sub))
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
    print('券日 %d，%d 只，%d 日；每日期望按 min(90%%/n, 45%%) 加权\n'
          % (len(t), t['sym'].nunique(), len(days)))
    print('%-10s %-6s %-8s %10s %9s %7s %7s %8s' %
          ('门槛', '只数', '选券', '日均', '年化', 't', '胜率', '回撤'))
    res = {}
    for gate in [-0.4, -0.6]:
        for n in [3, 4, 5, 6, 8]:
            for method in ['gap', 'score']:
                ser = daily(t, gate, n, method)
                v = [ser[d] for d in days]
                mu, ann, tv, wr, dd = stat(v)
                res[(gate, n, method)] = v
                lab = '纯深度' if method == 'gap' else '复合分'
                mark = ''
                if gate == -0.4 and n == 6 and method == 'gap':
                    mark = ' ←v20.0'
                elif gate == -0.4 and n == 6 and method == 'score':
                    mark = ' ←v20.1'
                print('%-10s %-6d %-8s %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%%%s'
                      % ('%.1f%%' % gate, n, lab, mu, ann, tv, wr, dd, mark))
        print()

    base = np.array(res[(-0.4, 6, 'score')])
    print('相对 v20.1（复合分 / -0.4% / 6 只）：')
    print('%-24s %10s %8s %8s %7s' % ('方案', '日均', '提升', '逐日赢', 't'))
    for k in [(-0.4, 5, 'score'), (-0.4, 4, 'score'), (-0.4, 3, 'score'),
              (-0.6, 5, 'score'), (-0.6, 4, 'score'), (-0.4, 5, 'gap')]:
        v = np.array(res[k])
        d = v - base
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('%-24s %+9.4f%% %+7.1f%% %7.1f%% %+7.2f'
              % ('%.1f%% × %d 只 %s' % (k[0], k[1], '复合分' if k[2] == 'score' else '纯深度'),
                 v.mean(), (v.mean() / base.mean() - 1) * 100, (d > 0).mean() * 100, tv))


if __name__ == '__main__':
    main()