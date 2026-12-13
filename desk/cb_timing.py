# -*- coding: utf-8 -*-
"""给转债策略加趋势闸：EW 指数在均线上才持仓。"""
import sys

import pandas as pd

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_bt as cb  # noqa: E402

P, A = cb.load_panel()
R = P.pct_change()
elig = (P >= 80) & (P <= 150) & P.notna()
w = elig.astype(float)
w = w.div(w.sum(axis=1), axis=0)
ew = (w.shift(1) * R).sum(axis=1)
idx = (1 + ew.fillna(0)).cumprod()


def gated(r, ma):
    g = (idx > idx.rolling(ma).mean()).shift(1).fillna(False)
    out = r.where(g, 0.0)
    return out


base = {
    'EW': ew,
}
r_lp, _, _ = cb.run(P, A, cb.score_price, N=20, freq='W', cost=0.0005)
r_lv, _, _ = cb.run(P, A, cb.score_lowvol, N=10, freq='W', pmax=130, cost=0.0005)
r_lp10, _, _ = cb.run(P, A, cb.score_price, N=10, freq='W', cost=0.0005)

for ma in (60, 120, 200):
    cb.report('EW 闸%d' % ma, gated(ew, ma))
for ma in (60, 120, 200):
    cb.report('低价20 闸%d' % ma, gated(r_lp, ma))
for ma in (120, 200):
    cb.report('低波10 闸%d' % ma, gated(r_lv, ma))
for ma in (120, 200):
    cb.report('低价10 闸%d' % ma, gated(r_lp10, ma))
cb.report('低价20 无闸(0.05%成本)', r_lp)
cb.report('低波10 无闸', r_lv)
