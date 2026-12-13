# -*- coding: utf-8 -*-
"""定稿口径复核：低价+流动性倾斜、宽度闸、90 止损。输出逐年、换手、分半样本。"""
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


def score(P, A):
    rp = P.rank(axis=1, pct=True)
    rl = (-A.rolling(20).median()).rank(axis=1, pct=True)
    return rp + 0.2 * rl


r, turn, W = cb.run(P, A, score, N=30, freq='W', pmin=95, pmax=125, amin=5e6, cost=0.0005)
r = r.where(GATE, 0.0)

s = cb.stats(r)
print('全期 年化 %.2f%% 回撤 %.2f%% 卡玛 %.2f 夏普 %.2f 波动 %.2f%%' %
      (s['cagr'], s['mdd'], s['calmar'], s['sharpe'], s['vol']))
yr = {k: round(((1 + g).prod() - 1) * 100, 1) for k, g in r.groupby(r.index.year)}
print('逐年', yr)
print('平均年换手 %.1f 倍' % (turn / (len(r) / 244.0)))

for a, b in (('2019-01-01', '2022-12-31'), ('2023-01-01', '2026-12-31')):
    x = r[(r.index >= a) & (r.index <= b)]
    ss = cb.stats(x)
    print('%s~%s 年化 %.2f%% 回撤 %.2f%% 卡玛 %.2f' % (a[:4], b[:4], ss['cagr'], ss['mdd'], ss['calmar']))

m26 = r[(r.index >= '2026-01-01')]
print('2026 月度', {str(k): round(((1 + g).prod() - 1) * 100, 1) for k, g in m26.groupby(m26.index.month)})
print('当前宽度 %.1f%% 闸 %s' % (above.iloc[-1] * 100, '开' if above.iloc[-1] > 0.5 else '关'))
