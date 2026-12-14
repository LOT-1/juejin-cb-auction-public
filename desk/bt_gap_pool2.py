# coding=utf-8
"""Q5：候选前沿的逐月确认 + 差异显著性

对三个候选格子做逐月分解，并算"相对现行"的逐日差异 t。
只有差异 t>=2 且月份不是靠一两个月撑起，才允许落地。
"""
from __future__ import print_function

import numpy as np

from bt_gap_pool import build, run
import bt_gap_pool as Q


def series(t, gap_hi_pct, n_orders):
    out = {}
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= Q.GAP_LO * 100) & (g['gap'] <= gap_hi_pct) &
              (g['amt20'] >= Q.AMT20_MIN) & (g['prev'] >= Q.P_MIN) & (g['prev'] <= Q.P_MAX) &
              (g['ret1'] >= Q.RET1_FLOOR * 100)]
        if not len(c):
            out[day] = 0.0
            continue
        sc = Q.W_GAP * Q.zs(-c['gap']) + Q.W_MOM * Q.zs(c['mom5']) + Q.W_AMT * Q.zs(c['amt20'])
        sub = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        out[day] = float((sub['net'].values * (Q.CAP / len(sub))).sum()) / 100.0
    return out


def main():
    t = build()
    cells = {'现行 -0.4%×6': (-0.4, 6), '-0.6%×6': (-0.6, 6), '-0.6%×4': (-0.6, 4),
             '-0.7%×5': (-0.7, 5), '-0.8%×6': (-0.8, 6)}
    ser = {k: series(t, *v) for k, v in cells.items()}
    days = sorted(ser['现行 -0.4%×6'].keys())

    mm = {}
    for d in days:
        mm.setdefault(str(d)[:7], []).append(d)
    print('%-9s' % '月份', end='')
    for k in cells:
        print('%16s' % k, end='')
    print()
    for m in sorted(mm):
        print('%-9s' % m, end='')
        for k in cells:
            v = np.mean([ser[k][d] for d in mm[m]])
            print('%15.4f%%' % v, end='')
        print()
    print('%-9s' % '全期', end='')
    for k in cells:
        print('%15.4f%%' % np.mean([ser[k][d] for d in days]), end='')
    print('\n')

    base = np.array([ser['现行 -0.4%×6'][d] for d in days])
    for k in cells:
        if k.startswith('现行'):
            continue
        x = np.array([ser[k][d] for d in days])
        dif = x - base
        mu, sd = dif.mean(), dif.std(ddof=1)
        tv = mu / (sd / np.sqrt(len(dif)))
        win = (dif > 0).mean() * 100
        months_win = sum(1 for m in sorted(mm)
                         if np.mean([ser[k][d] for d in mm[m]]) >
                         np.mean([ser['现行 -0.4%×6'][d] for d in mm[m]]))
        print('%-12s vs 现行：日均差 %+.4f%%  t=%+.2f  逐日赢 %4.1f%%  逐月赢 %d/%d'
              % (k, mu, tv, win, months_win, len(mm)))


if __name__ == '__main__':
    main()