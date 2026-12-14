# coding=utf-8
"""Z3：只数 6→5 的逐月稳健性（真实分仓公式）"""
from __future__ import print_function

import numpy as np

from bt_gap_real import build, daily

import bt_gap_pool as Q


def main():
    t = build()
    days = sorted(t['date'].unique())
    s6 = daily(t, -0.4, 6, 'score')
    s5 = daily(t, -0.4, 5, 'score')
    s4 = daily(t, -0.4, 4, 'score')
    s6g = daily(t, -0.4, 6, 'gap')
    s5g = daily(t, -0.4, 5, 'gap')

    mm = {}
    for d in days:
        mm.setdefault(str(d)[:7], []).append(d)
    print('%-9s %10s %10s %8s %10s %10s' %
          ('月份', '6只(复合)', '5只(复合)', '差', '6只(深度)', '5只(深度)'))
    win = 0
    for m in sorted(mm):
        a = np.mean([s6[d] for d in mm[m]])
        b = np.mean([s5[d] for d in mm[m]])
        c = np.mean([s6g[d] for d in mm[m]])
        e = np.mean([s5g[d] for d in mm[m]])
        win += 1 if b > a else 0
        print('%-9s %+9.4f%% %+9.4f%% %+7.4f%% %+9.4f%% %+9.4f%%'
              % (m, a, b, b - a, c, e))
    print('逐月 5只>6只：%d/%d（复合分口径）' % (win, len(mm)))

    for lab, base, cand in [('复合分', s6, s5), ('纯深度', s6g, s5g)]:
        d = np.array([cand[x] - base[x] for x in days])
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('%-8s 日均差 %+.4f%%  t=%+.2f  逐日赢 %.1f%%  最差日差 %+.4f%%'
              % (lab, d.mean(), tv, (d > 0).mean() * 100, d.min()))

    # 4 只与 5 只的差（都显著时再谈取舍）
    d = np.array([s4[x] - s5[x] for x in days])
    tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    print('4只 vs 5只：日均差 %+.4f%%  t=%+.2f' % (d.mean(), tv))


if __name__ == '__main__':
    main()