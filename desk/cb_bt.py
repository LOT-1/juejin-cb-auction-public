# -*- coding: utf-8 -*-
"""可转债日线面板与周频轮动回测。

数据：quant_sim/data_cb2/*.csv（含已退市），字段 eob/open/high/low/close/volume/amount。
口径：周五收盘定权，下周持有；成本按换手计；不做 T+0、不计封板。
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
COST = 0.0012


def load_panel(folder='data_cb2'):
    files = sorted(glob.glob(os.path.join(ROOT, folder, '*.csv')))
    if not files:
        raise SystemExit('no csv in ' + folder)
    close, amount = {}, {}
    for f in files:
        sym = os.path.basename(f)[:-4].replace('_', '.')
        try:
            x = pd.read_csv(f, usecols=['eob', 'close', 'amount'])
        except Exception:
            continue
        if len(x) < 30:
            continue
        x['eob'] = pd.to_datetime(x['eob']).dt.tz_localize(None)
        x = x.drop_duplicates('eob').set_index('eob')
        close[sym] = x['close']
        amount[sym] = x['amount']
    P = pd.DataFrame(close).sort_index()
    A = pd.DataFrame(amount).reindex(P.index)
    return P, A


def stats(r):
    r = r.dropna()
    if len(r) < 60:
        return dict(cagr=np.nan, mdd=np.nan, calmar=np.nan, sharpe=np.nan, vol=np.nan)
    nav = (1 + r).cumprod()
    yrs = len(r) / 244.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    mdd = (nav / nav.cummax() - 1).min()
    vol = r.std() * np.sqrt(244)
    sharpe = (r.mean() * 244) / vol if vol > 0 else np.nan
    return dict(cagr=cagr * 100, mdd=mdd * 100, calmar=cagr / abs(mdd) if mdd else np.nan,
                sharpe=sharpe, vol=vol * 100)


def week_ends(idx):
    s = pd.Series(idx, index=idx)
    g = s.groupby([idx.isocalendar().year, idx.isocalendar().week]).max()
    return pd.DatetimeIndex(sorted(set(g.values)))


def run(P, A, score_fn, N=10, freq='W', cost=COST, min_listed=60,
        pmin=80, pmax=150, amin=5e6, warmup=120):
    """score_fn(P, A) -> DataFrame 打分（越小越优先）。"""
    R = P.pct_change()
    listed = P.notna().cumsum()
    liq = A.rolling(20, min_periods=10).median()
    sc = score_fn(P, A)
    dates = P.index[warmup:]
    if freq == 'W':
        reb = week_ends(dates)
    else:
        reb = pd.DatetimeIndex(pd.Series(dates, index=dates).groupby(
            [dates.year, dates.month]).max().values)

    elig = (P >= pmin) & (P <= pmax) & (listed >= min_listed) & (liq >= amin) & P.notna()
    pos = P.index.get_indexer(reb)
    weights = pd.DataFrame(0.0, index=reb, columns=P.columns)
    for i, d in enumerate(reb):
        ok = elig.loc[d]
        s = sc.loc[d][ok].dropna()
        if len(s) < N:
            continue
        pick = s.nsmallest(N).index
        weights.loc[d, pick] = 1.0 / len(pick)

    # 逐周推进，权重随价格漂移
    port = pd.Series(0.0, index=dates)
    cur = pd.Series(0.0, index=P.columns)
    prev_nav = 1.0
    turn_cost = 0.0
    for i, d in enumerate(reb):
        nxt = reb[i + 1] if i + 1 < len(reb) else dates[-1]
        tgt = weights.loc[d]
        turnover = float((tgt - cur).abs().sum())
        turn_cost += turnover * cost
        seg = R.loc[(R.index > d) & (R.index <= nxt)]
        if len(seg) == 0:
            continue
        w = cur.copy() if i == 0 else cur.copy()
        # 应用目标权重（假设在 d 收盘调仓）
        w = tgt.copy()
        vals = []
        for dt, row in seg.iterrows():
            r = (w * row.fillna(0)).sum() / max(w.sum(), 1e-9) if w.sum() > 0 else 0.0
            vals.append((dt, r))
            w = w * (1 + row.fillna(0))
            ssum = w.sum()
            if ssum > 0:
                w = w / ssum
        for dt, r in vals:
            port.loc[dt] = r
        cur = w
    port = port - turn_cost / max(len(dates), 1)
    return port, turn_cost, weights


def score_price(P, A):
    return P


def score_mom(P, A):
    return -(P / P.shift(20) - 1)


def score_rev(P, A):
    return (P / P.shift(20) - 1)


def score_lowvol(P, A):
    return P.pct_change().rolling(20).std()


def report(name, r, start='2019-01-01'):
    r = r[r.index >= start]
    s = stats(r)
    yr = {str(k): round(((1 + g).prod() - 1) * 100, 1) for k, g in r.groupby(r.index.year)}
    print('%-26s 年化 %6.2f%% 回撤 %7.2f%% 卡玛 %5.2f 夏普 %5.2f 波动 %5.2f  逐年 %s'
          % (name, s['cagr'], s['mdd'], s['calmar'], s['sharpe'], s['vol'], yr))
    return s
