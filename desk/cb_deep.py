# -*- coding: utf-8 -*-
"""转债策略深研：择时、选券、结构三组对照。"""
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_bt as cb  # noqa: E402

P, A = cb.load_panel()
R = P.pct_change()


def idx_ew():
    w = ((P >= 80) & (P <= 150) & P.notna()).astype(float)
    w = w.div(w.sum(axis=1), axis=0)
    return (1 + (w.shift(1) * R).sum(axis=1).fillna(0)).cumprod()


IDX = idx_ew()


def gate_ma(ma):
    return (IDX > IDX.rolling(ma).mean()).shift(1).fillna(False)


def gate_band(ma, buf):
    cond = pd.Series(np.nan, index=IDX.index)
    on = False
    for d in IDX.index:
        x = IDX[d]
        m = IDX.rolling(ma).mean()[d]
        if np.isnan(m):
            cond[d] = False
            continue
        if on and x < m * (1 - buf):
            on = False
        elif (not on) and x > m * (1 + buf):
            on = True
        cond[d] = on
    return cond.shift(1).fillna(False)


def gate_breadth(n=20, thr=0.5):
    above = (P > P.rolling(n).mean()).sum(axis=1) / P.notna().sum(axis=1)
    return (above > thr).shift(1).fillna(False)


def gate_abs(mom=60):
    return (IDX > IDX.shift(mom)).shift(1).fillna(False)


def ev(name, r, g=None):
    if g is not None:
        r = r.where(g, 0.0)
    s = cb.stats(r)
    seg = lambda a, b: r[(r.index >= a) & (r.index <= b)]
    y26 = (1 + seg('2026-01-01', '2026-12-31')).prod() - 1
    y2426 = (1 + seg('2024-01-01', '2026-12-31')).prod() - 1
    y19_23 = (1 + seg('2019-01-01', '2023-12-31')).prod() - 1
    print('%-30s 年化%6.2f 回撤%7.2f 卡玛%5.2f 夏普%5.2f | 26年%6.1f 24-26%6.1f 19-23%7.1f'
          % (name, s['cagr'], s['mdd'], s['calmar'], s['sharpe'],
             y26 * 100, y2426 * 100, y19_23 * 100))
    return s


BASE, _, _ = cb.run(P, A, cb.score_price, N=30, freq='W', pmin=95, pmax=125,
                    amin=1e7, cost=0.0005)

print('— 择时 —')
for ma in (20, 40, 60, 90, 120):
    ev('MA%d' % ma, BASE, gate_ma(ma))
for buf in (0.01, 0.02, 0.03):
    ev('MA60 带宽%.0f%%' % (buf * 100), BASE, gate_band(60, buf))
for n, thr in ((20, 0.4), (20, 0.5), (20, 0.6), (60, 0.5)):
    ev('宽度%d日>%.0f%%' % (n, thr * 100), BASE, gate_breadth(n, thr))
for m in (20, 60, 120):
    ev('绝对动量%d日' % m, BASE, gate_abs(m))
ev('无闸', BASE)
