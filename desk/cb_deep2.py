# -*- coding: utf-8 -*-
"""转债深研 2：流动性口径修正 + 择时组合 + 选券组合。"""
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_bt as cb  # noqa: E402

P, A = cb.load_panel()
R = P.pct_change()
w = ((P >= 80) & (P <= 150) & P.notna()).astype(float)
w = w.div(w.sum(axis=1), axis=0)
IDX = (1 + (w.shift(1) * R).sum(axis=1).fillna(0)).cumprod()


def g_ma(ma):
    return (IDX > IDX.rolling(ma).mean()).shift(1).fillna(False)


def g_breadth(n=20, thr=0.5):
    above = (P > P.rolling(n).mean()).sum(axis=1) / P.notna().sum(axis=1)
    return (above > thr).shift(1).fillna(False)


def g_abs(m=20):
    return (IDX > IDX.shift(m)).shift(1).fillna(False)


def ev(name, r, g=None):
    if g is not None:
        r = r.where(g, 0.0)
    s = cb.stats(r)
    seg = lambda a, b: r[(r.index >= a) & (r.index <= b)]
    y26 = (1 + seg('2026-01-01', '2026-12-31')).prod() - 1
    a = (1 + seg('2019-01-01', '2023-12-31')).prod() - 1
    b = (1 + seg('2024-01-01', '2026-12-31')).prod() - 1
    print('%-32s 年化%6.2f 回撤%7.2f 卡玛%5.2f 夏普%5.2f | 26年%6.1f 19-23%7.1f 24-26%6.1f'
          % (name, s['cagr'], s['mdd'], s['calmar'], s['sharpe'], y26 * 100, a * 100, b * 100))
    return s


B5, _, _ = cb.run(P, A, cb.score_price, N=30, freq='W', pmin=95, pmax=125,
                  amin=5e6, cost=0.0005)
B10, _, _ = cb.run(P, A, cb.score_price, N=30, freq='W', pmin=95, pmax=125,
                   amin=1e7, cost=0.0005)
print('— 基准 —')
ev('低价30 流动性500万', B5)
ev('低价30 流动性1000万', B10)
ev('低价30 500万+MA60', B5, g_ma(60))
ev('低价30 1000万+MA60', B10, g_ma(60))

print('— 择时 —')
for n, t in ((15, .5), (20, .45), (20, .5), (20, .55), (25, .5), (30, .5)):
    ev('宽度%d>%.0f%%' % (n, t * 100), B5, g_breadth(n, t))
ev('MA60 或 宽度20>50%', B5, g_ma(60) | g_breadth(20, .5))
ev('MA60 且 宽度20>50%', B5, g_ma(60) & g_breadth(20, .5))
ev('绝对20 且 宽度20>50%', B5, g_abs(20) & g_breadth(20, .5))
ev('绝对20 或 宽度20>50%', B5, g_abs(20) | g_breadth(20, .5))
ev('绝对20', B5, g_abs(20))
