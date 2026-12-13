# -*- coding: utf-8 -*-
"""执行时点 2：周四信号 → 周五开盘/收盘成交。"""
import sys

import pandas as pd

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_exec as X  # noqa: E402
import cb_bt as cb  # noqa: E402

P, O, A, SC, ELIG, GATE = X.P, X.O, X.A, X.SC, X.ELIG, X.GATE


def run_thu(price='close', N=30, cost=0.0005):
    dates = P.index[120:]
    reb = cb.week_ends(dates)
    port = pd.Series(0.0, index=dates)
    cur = pd.Series(dtype=float)
    for i, fri in enumerate(reb):
        pos = P.index.get_loc(fri)
        if pos == 0:
            continue
        thu = P.index[pos - 1]
        if GATE.loc[thu]:
            ok = ELIG.loc[thu]
            s = SC.loc[thu][ok].dropna()
            tgt = pd.Series(0.0, index=P.columns)
            if len(s) >= N:
                pick = s.nsmallest(N).index
                tgt[pick] = 1.0 / len(pick)
        else:
            tgt = pd.Series(0.0, index=P.columns)
        nxt = reb[i + 1] if i + 1 < len(reb) else dates[-1]
        xpos = P.index.get_loc(nxt)
        px = O if price == 'open' else P
        e_day, x_day = fri, P.index[xpos]
        r = px.loc[x_day] / px.loc[e_day] - 1
        r = r.reindex(tgt.index).fillna(0.0)
        turn = float((tgt - cur).abs().sum()) if len(cur) else float(tgt.sum())
        seg = float((tgt * r).sum()) - turn * cost
        days = P.index[(P.index >= e_day) & (P.index < x_day)]
        for dt in days:
            port.loc[dt] = (1 + seg) ** (1.0 / max(len(days), 1)) - 1
        cur = pd.Series(0.0, index=P.columns)
        cur[tgt.index] = tgt.values
    return port


print('— 周四信号，周五成交 —')
X.ev('周四信号→周五收盘', run_thu('close'))
X.ev('周四信号→周五开盘', run_thu('open'))
