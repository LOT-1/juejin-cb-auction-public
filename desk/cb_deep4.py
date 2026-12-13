# -*- coding: utf-8 -*-
"""转债深研 4：组合因子、价格带、调仓频率、90 止损。"""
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


def mix(w_mom=0.0, w_vol=0.0, w_liq=0.0):
    rp = P.rank(axis=1, pct=True)
    rm = (-(P / P.shift(20) - 1)).rank(axis=1, pct=True)
    rv = P.pct_change().rolling(20).std().rank(axis=1, pct=True)
    rl = (-A.rolling(20).median()).rank(axis=1, pct=True)
    return rp + w_mom * rm + w_vol * rv + w_liq * rl


def ev(name, r, gate=True):
    if gate:
        r = r.where(GATE, 0.0)
    s = cb.stats(r)
    seg = lambda a, b: r[(r.index >= a) & (r.index <= b)]
    print('%-32s 年化%6.2f 回撤%7.2f 卡玛%5.2f 夏普%5.2f | 26年%6.1f 19-23%7.1f 24-26%6.1f'
          % (name, s['cagr'], s['mdd'], s['calmar'], s['sharpe'],
             ((1 + seg('2026-01-01', '2026-12-31')).prod() - 1) * 100,
             ((1 + seg('2019-01-01', '2023-12-31')).prod() - 1) * 100,
             ((1 + seg('2024-01-01', '2026-12-31')).prod() - 1) * 100))


def bt(score, N=30, pmin=95, pmax=125, amin=5e6, freq='W'):
    fn = score if callable(score) else (lambda p, a, _s=score: _s)
    r, _, _ = cb.run(P, A, fn, N=N, freq=freq, pmin=pmin, pmax=pmax, amin=amin, cost=0.0005)
    return r


def run_stop(score, stop=90.0, N=30, pmin=95, pmax=125, amin=5e6, cost=0.0005):
    """周频调仓，盘中收盘价跌破 stop 的持仓当日清掉，资金留现金到下次调仓。"""
    R2 = P.pct_change()
    listed = P.notna().cumsum()
    liq = A.rolling(20, min_periods=10).median()
    sc = score if isinstance(score, pd.DataFrame) else score(P, A)
    dates = P.index[120:]
    reb = cb.week_ends(dates)
    elig = (P >= pmin) & (P <= pmax) & (listed >= 60) & (liq >= amin) & P.notna()
    port = pd.Series(0.0, index=dates)
    cur = pd.Series(0.0, index=P.columns)
    for i, d in enumerate(reb):
        ok = elig.loc[d]
        s = sc.loc[d][ok].dropna()
        tgt = pd.Series(0.0, index=P.columns)
        if len(s) >= N:
            pick = s.nsmallest(N).index
            tgt[pick] = 1.0 / len(pick)
        turn = float((tgt - cur).abs().sum())
        cost_i = turn * cost
        nxt = reb[i + 1] if i + 1 < len(reb) else dates[-1]
        seg = R2.loc[(R2.index > d) & (R2.index <= nxt)]
        w = tgt.copy()
        for dt, row in seg.iterrows():
            ret = (w * row.fillna(0)).sum() if w.sum() > 0 else 0.0
            port.loc[dt] = ret - (cost_i if dt == seg.index[0] else 0.0)
            w = w * (1 + row.fillna(0))
            # 止损：当日收盘跌破 stop 的清零
            px = P.loc[dt]
            dead = [k for k in w.index[w > 0] if pd.notna(px.get(k)) and px[k] < stop]
            for k in dead:
                w[k] = 0.0
            if w.sum() > 0:
                w = w / w.sum()
        cur = w
    return port


print('— 因子组合 —')
for k in (0.1, 0.2, 0.3):
    ev('低价+流动性%.1f' % k, bt(mix(w_liq=k)))
ev('低价+低波0.3+流动性0.1', bt(mix(w_vol=0.3, w_liq=0.1)))
ev('低价+低波0.2+流动性0.1', bt(mix(w_vol=0.2, w_liq=0.1)))
ev('低价+高波-0.1+流动性0.1', bt(mix(w_vol=-0.1, w_liq=0.1)))

print('— 价格带（流动性0.2） —')
F = mix(w_liq=0.2)
for lo, hi in ((90, 125), (95, 125), (95, 130), (100, 130), (100, 125)):
    ev('p%d~%d' % (lo, hi), bt(F, pmin=lo, pmax=hi))

print('— 频率 —')
ev('月调仓', bt(F, freq='M'))
ev('周调仓', bt(F, freq='W'))

print('— 止损 —')
ev('周频 无止损', bt(F))
ev('周频 90止损', run_stop(F, stop=90), gate=False)
ev('周频 85止损', run_stop(F, stop=85), gate=False)
