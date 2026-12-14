# coding=utf-8
"""Q6：12 月为什么变差——候选数量还是信号失效"""
from __future__ import print_function

import numpy as np

from bt_gap_pool import build
import bt_gap_pool as Q


def main():
    t = build()
    print('%-9s %7s %9s %9s %9s %9s %9s' %
          ('月份', '券日', '候选-0.4', '候选-0.7', '候选-1.5', '平均低开', '深度≥1.5%笔数'))
    for m, g in t.groupby(t['date'].map(lambda d: str(d)[:7])):
        c = g[(g['gap'] >= Q.GAP_LO * 100) & (g['amt20'] >= Q.AMT20_MIN) &
              (g['prev'] >= Q.P_MIN) & (g['prev'] <= Q.P_MAX) &
              (g['ret1'] >= Q.RET1_FLOOR * 100)]
        print('%-9s %7d %9.1f %9.1f %9.1f %8.2f%% %9.1f'
              % (m, len(g),
                 (c['gap'] <= -0.4).sum() / c['date'].nunique(),
                 (c['gap'] <= -0.7).sum() / c['date'].nunique(),
                 (c['gap'] <= -1.5).sum() / c['date'].nunique(),
                 c['gap'].mean(), (c['gap'] <= -1.5).sum()))

    print('\n=== 各月"深度低开"这一档本身的单笔收益（检验信号是否衰减）===')
    print('%-9s %10s %10s %10s' % ('月份', '≤-0.7单笔', '≤-1.5单笔', '全部单笔'))
    for m, g in t.groupby(t['date'].map(lambda d: str(d)[:7])):
        c = g[(g['gap'] >= Q.GAP_LO * 100) & (g['amt20'] >= Q.AMT20_MIN) &
              (g['prev'] >= Q.P_MIN) & (g['prev'] <= Q.P_MAX) &
              (g['ret1'] >= Q.RET1_FLOOR * 100)]
        a = c[c['gap'] <= -0.7]
        b = c[c['gap'] <= -1.5]
        print('%-9s %+9.1fbp %+9.1fbp %+9.1fbp'
              % (m, a['net'].mean() if len(a) else float('nan'),
                 b['net'].mean() if len(b) else float('nan'), c['net'].mean()))


if __name__ == '__main__':
    main()