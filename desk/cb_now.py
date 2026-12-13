# -*- coding: utf-8 -*-
"""当前转债池状态：等权指数与 60 日线、低价 30 只名单。"""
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
ma60 = idx.rolling(60).mean()
print('指数 %.4f  60日线 %.4f  差 %+.2f%%  闸 %s' % (
    idx.iloc[-1], ma60.iloc[-1], (idx.iloc[-1] / ma60.iloc[-1] - 1) * 100,
    '开' if idx.iloc[-1] > ma60.iloc[-1] else '关'))

d = P.index[-1]
listed = P.notna().cumsum()
liq = A.rolling(20, min_periods=10).median()
ok = (P.loc[d] >= 95) & (P.loc[d] <= 125) & (listed.loc[d] >= 60) & (liq.loc[d] >= 1e7)
s = P.loc[d][ok].sort_values()
pick = s.head(30)
print('日期', d.date(), '可选', int(ok.sum()), '取', len(pick))
for sym, px in pick.items():
    print('%s %.2f' % (sym, px))
