# -*- coding: utf-8 -*-
"""转债深研 3：选券因子与持仓数，统一用宽度闸 20>50%。"""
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
above = (P > P.rolling(20).mean()).sum(axis=1) / P.notna().sum(axis=1)
GATE = (above > 0.5).shift(1).fillna(False)
print('今日宽度 %.1f%% 闸 %s' % (above.iloc[-1] * 100, '开' if above.iloc[-1] > 0.5 else '关'))


def mix(w_mom=0.0, w_vol=0.0, w_liq=0.0):
    rp = P.rank(axis=1, pct=True)
    rm = (-(P / P.shift(20) - 1)).rank(axis=1, pct=True)
    rv = P.pct_change().rolling(20).std().rank(axis=1, pct=True)
    rl = (-A.rolling(20).median()).rank(axis=1, pct=True)
    return rp + w_mom * rm + w_vol * rv + w_liq * rl


def ev(name, r):
    r = r.where(GATE, 0.0)
    s = cb.stats(r)
    seg = lambda a, b: r[(r.index >= a) & (r.index <= b)]
    print('%-30s 年化%6.2f 回撤%7.2f 卡玛%5.2f 夏普%5.2f | 26年%6.1f 19-23%7.1f 24-26%6.1f'
          % (name, s['cagr'], s['mdd'], s['calmar'], s['sharpe'],
             ((1 + seg('2026-01-01', '2026-12-31')).prod() - 1) * 100,
             ((1 + seg('2019-01-01', '2023-12-31')).prod() - 1) * 100,
             ((1 + seg('2024-01-01', '2026-12-31')).prod() - 1) * 100))


def bt(score, N=30, pmin=95, pmax=125, amin=5e6):
    fn = score if callable(score) else (lambda p, a, _s=score: _s)
    r, _, _ = cb.run(P, A, fn, N=N, freq='W', pmin=pmin, pmax=pmax, amin=amin, cost=0.0005)
    return r


print('— 因子 —')
ev('纯低价 N30', bt(cb.score_price))
for k in (0.1, 0.2, 0.3):
    ev('低价+动量%.1f' % k, bt(mix(w_mom=k)))
for k in (0.1, 0.2, 0.3):
    ev('低价+低波%.1f' % k, bt(mix(w_vol=k)))
for k in (-0.1, -0.2, -0.3):
    ev('低价+高波%.1f' % k, bt(mix(w_vol=k)))
ev('低价+流动性0.2', bt(mix(w_liq=0.2)))

print('— 持仓数 —')
for N in (20, 25, 35, 40):
    ev('纯低价 N%d' % N, bt(cb.score_price, N=N))
for N in (20, 25, 35):
    ev('低价+动量0.2 N%d' % N, bt(mix(w_mom=0.2), N=N))
