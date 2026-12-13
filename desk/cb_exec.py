# -*- coding: utf-8 -*-
"""转债策略执行时点压力测试：收盘信号 → 次日开盘成交。"""
import glob
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_bt as cb  # noqa: E402

ROOT = r'C:\Users\user\掘金'


def load_all(folder='data_cb2'):
    close, opn, amount = {}, {}, {}
    for f in sorted(glob.glob(os.path.join(ROOT, folder, '*.csv'))):
        sym = os.path.basename(f)[:-4].replace('_', '.')
        try:
            x = pd.read_csv(f, usecols=['eob', 'open', 'close', 'amount'])
        except Exception:
            continue
        if len(x) < 30:
            continue
        x['eob'] = pd.to_datetime(x['eob']).dt.tz_localize(None)
        x = x.drop_duplicates('eob').set_index('eob')
        close[sym], opn[sym], amount[sym] = x['close'], x['open'], x['amount']
    P = pd.DataFrame(close).sort_index()
    O = pd.DataFrame(opn).reindex(P.index)
    A = pd.DataFrame(amount).reindex(P.index)
    return P, O, A


P, O, A = load_all()
R = P.pct_change()
w = ((P >= 80) & (P <= 150) & P.notna()).astype(float)
w = w.div(w.sum(axis=1), axis=0)
IDX = (1 + (w.shift(1) * R).sum(axis=1).fillna(0)).cumprod()
above = (P > P.rolling(20).mean()).sum(axis=1) / P.notna().sum(axis=1)
GATE = above > 0.5


def score(P, A):
    rp = P.rank(axis=1, pct=True)
    rl = (-A.rolling(20).median()).rank(axis=1, pct=True)
    return rp + 0.2 * rl


SC = score(P, A)
listed = P.notna().cumsum()
liq = A.rolling(20, min_periods=10).median()
ELIG = (P >= 95) & (P <= 125) & (listed >= 60) & (liq >= 5e6) & P.notna()


def run_open(sig_lag=1, cost=0.0005, N=30):
    """sig_lag=1：周五收盘出信号，下周一开盘成交。
    返回日收益序列（按区间几何链接，区间内等权）。"""
    dates = P.index[120:]
    reb = cb.week_ends(dates)
    port = pd.Series(0.0, index=dates)
    cur = pd.Series(dtype=float)
    for i, d in enumerate(reb):
        if not GATE.loc[d]:
            tgt = pd.Series(dtype=float)
        else:
            ok = ELIG.loc[d]
            s = SC.loc[d][ok].dropna()
            tgt = pd.Series(0.0, index=P.columns)
            if len(s) >= N:
                pick = s.nsmallest(N).index
                tgt[pick] = 1.0 / len(pick)
        pos = P.index.get_loc(d)
        entry_i = pos + sig_lag
        nxt = reb[i + 1] if i + 1 < len(reb) else dates[-1]
        exit_i = P.index.get_loc(nxt) + sig_lag
        exit_i = min(exit_i, len(P.index) - 1)
        if entry_i >= len(P.index) or exit_i <= entry_i:
            continue
        e_day, x_day = P.index[entry_i], P.index[exit_i]
        r = O.loc[x_day] / O.loc[e_day] - 1
        r = r.reindex(tgt.index).fillna(0.0)
        turn = float((tgt - cur).abs().sum()) if len(cur) else float(tgt.sum())
        seg = float((tgt * r).sum()) - turn * cost
        # 把区间收益摊到每一天（用于统计）
        days = P.index[(P.index >= e_day) & (P.index < x_day)]
        for dt in days:
            port.loc[dt] = (1 + seg) ** (1.0 / max(len(days), 1)) - 1
        cur = pd.Series(0.0, index=P.columns)
        cur[tgt.index] = tgt.values
    return port


def ev(name, r):
    s = cb.stats(r)
    seg = lambda a, b: r[(r.index >= a) & (r.index <= b)]
    print('%-30s 年化%6.2f 回撤%7.2f 卡玛%5.2f 夏普%5.2f | 26年%6.1f 19-23%7.1f 24-26%6.1f'
          % (name, s['cagr'], s['mdd'], s['calmar'], s['sharpe'],
             ((1 + seg('2026-01-01', '2026-12-31')).prod() - 1) * 100,
             ((1 + seg('2019-01-01', '2023-12-31')).prod() - 1) * 100,
             ((1 + seg('2024-01-01', '2026-12-31')).prod() - 1) * 100))


# 基线：收盘价成交（cb.run 口径，含宽度闸）
r0, _, _ = cb.run(P, A, score, N=30, freq='W', pmin=95, pmax=125, amin=5e6, cost=0.0005)
GATE_S = GATE.shift(1).fillna(False)
print('— 执行时点 —')
ev('收盘信号→收盘成交（基线）', r0.where(GATE_S, 0.0))
ev('周五收盘→周一开盘', run_open(sig_lag=1))
