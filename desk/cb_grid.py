# -*- coding: utf-8 -*-
"""低价转债：价格区间、持仓数、趋势闸的二维小网格。"""
import sys

import pandas as pd

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_bt as cb  # noqa: E402

P, A = cb.load_panel()
R = P.pct_change()
w = ((P >= 80) & (P <= 150) & P.notna()).astype(float)
w = w.div(w.sum(axis=1), axis=0)
ew = (w.shift(1) * R).sum(axis=1)
idx = (1 + ew.fillna(0)).cumprod()
g60 = (idx > idx.rolling(60).mean()).shift(1).fillna(False)

best = None
for pmin in (80, 90, 95, 100):
    for pmax in (125, 130, 140):
        for N in (15, 20, 30):
            r, _, _ = cb.run(P, A, cb.score_price, N=N, freq='W',
                             pmin=pmin, pmax=pmax, cost=0.0005)
            r = r.where(g60, 0.0)
            s = cb.stats(r[r.index >= '2019-01-01'])
            if s['calmar'] and (best is None or s['calmar'] > best[0]):
                best = (s['calmar'], pmin, pmax, N, s)
            print('p%3d-%3d N%2d 年化 %5.2f%% 回撤 %6.2f%% 卡玛 %.2f 2026 %5.1f%%' % (
                pmin, pmax, N, s['cagr'], s['mdd'], s['calmar'],
                ((1 + r[r.index >= '2026-01-01']).prod() - 1) * 100))
print('BEST', best[1:4], best[4])
