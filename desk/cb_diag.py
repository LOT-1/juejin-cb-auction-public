# -*- coding: utf-8 -*-
"""诊断：等权基准、单券买入持有、低价组合 2026 的亏损来源。"""
import sys

import pandas as pd

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_bt as cb  # noqa: E402

P, A = cb.load_panel()
print('价格分布', P.stack().describe(percentiles=[.01, .05, .5, .95, .99]).round(2).to_dict())

# 单券：找一只 2019 年就在的
syms = [c for c in P.columns if P[c].notna().sum() > 1500][:3]
for s in syms:
    r = P[s].pct_change().dropna()
    cb.report('持有 ' + s, r)

# 等权全池：每周等权重，按 elig 过滤，不做排名
R = P.pct_change()
elig = (P >= 80) & (P <= 150) & (P.notna())
w = elig.astype(float)
w = w.div(w.sum(axis=1), axis=0)
port = (w.shift(1) * R).sum(axis=1)
cb.report('等权全池（日再平衡）', port)

# 低价 10 的 2026 持仓与亏损
import numpy as np
P2 = P[P.index >= '2026-01-01']
r, tc, weights = cb.run(P, A, cb.score_price, N=10, freq='W')
r26 = r[r.index >= '2026-01-01']
print('2026 低价10 累计 %.2f%%' % ((1 + r26).prod() - 1) * 100 if False else '')
print('2026 累计 %.2f%%' % (((1 + r26).prod() - 1) * 100))
last = weights.iloc[-1]
print('最后一周持仓', list(last[last > 0].index))
for s in last[last > 0].index:
    p = P[s].dropna()
    if len(p) > 30:
        print('  %s 现价 %.2f 60日 %+.1f%% 上市以来 %+.1f%%' % (
            s, p.iloc[-1], (p.iloc[-1] / p.iloc[-60] - 1) * 100, (p.iloc[-1] / p.iloc[0] - 1) * 100))
