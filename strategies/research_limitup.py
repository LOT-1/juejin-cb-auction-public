# -*- coding: utf-8 -*-
"""打板策略可行性验证：日线近似，收盘买入/次日收盘卖出。

数据只有前复权收盘价与成交额，没有 open/high/low，也没有逐笔封单。
所以这里验证的是"涨停隔日溢价"是否真实存在、在什么情绪条件下存在，
不是实盘收益承诺。实盘用 tick 封单/排队数据，结果会偏离。
"""
import json
import math
import os

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'data_all')


def load():
    close = pd.read_parquet(os.path.join(DATA, 'mx_close.parquet'))
    amount = pd.read_parquet(os.path.join(DATA, 'mx_amount.parquet')).reindex_like(close)
    uni = pd.read_csv(os.path.join(DATA, 'universe.csv'))
    names = dict(zip(uni.symbol, uni.name.fillna('')))
    cols = []
    for c in close.columns:
        if c.startswith('BJSE'):
            continue
        if 'ST' in str(names.get(c, '')):
            continue
        cols.append(c)
    return close[cols], amount[cols], names


def limit_threshold(sym):
    code = sym.split('.')[-1]
    if code.startswith('688') or code.startswith('300'):
        return 0.195
    return 0.095


def streak_df(limit_up):
    """连续涨停天数：cumsum 减去最近一次非涨停处的 cumsum。"""
    cum = limit_up.astype(int).cumsum()
    reset = cum.where(~limit_up).ffill().fillna(0)
    return (cum - reset).astype(int)


def backtest(close, amount, hold=1, maxpos=4, amt_min=1e8, min_streak=1, max_streak=2,
             gate=True, cost=0.002, start='2019-01-02', end=None):
    close = close.loc[start:end]
    amount = amount.loc[start:end]
    ret = close.pct_change()
    thr = pd.Series({c: limit_threshold(c) for c in close.columns})
    limit_up = ret >= thr
    streak = streak_df(limit_up)
    liq = amount.rolling(20, min_periods=10).mean()
    valid = (liq >= amt_min) & (close >= 2.0) & close.notna()
    fwd = close.pct_change().shift(-hold)
    lad = pd.read_csv(os.path.join(DATA, 'ladder.csv'), parse_dates=['eob']).set_index('eob')
    lad = lad.reindex(close.index).ffill()
    heat = (lad['limit_all'] >= 40) & (lad['max_streak'] >= 3)
    promo = (lad['l2'] + lad['l3'] + lad['l4p']) / lad['limit_all'].replace(0, np.nan) >= 0.22
    ok = heat & promo if gate else pd.Series(True, index=close.index)
    ok = ok.fillna(False)

    rows = []
    eq = 1.0
    curve = []
    cols = list(close.columns)
    for t in close.index:
        if not bool(ok.get(t, False)):
            curve.append((t, eq, 0.0, 0))
            continue
        mask = (valid.loc[t] & limit_up.loc[t]
                & (streak.loc[t] >= min_streak) & (streak.loc[t] <= max_streak))
        idx = [c for c in cols if bool(mask.get(c, False))]
        if not idx:
            curve.append((t, eq, 0.0, 0))
            continue
        amt_row = amount.loc[t, idx].astype(float)
        fwd_row = fwd.loc[t, idx].astype(float)
        keep = [c for c in idx if pd.notna(fwd_row.get(c))]
        if not keep:
            curve.append((t, eq, 0.0, 0))
            continue
        keep.sort(key=lambda c: -float(amt_row.get(c, 0)))
        sel = keep[:maxpos]
        r = float(fwd_row[sel].mean()) - cost
        port_r = r * (len(sel) / maxpos)
        eq *= (1 + port_r)
        curve.append((t, eq, port_r, len(sel)))
        for c in sel:
            rows.append(dict(date=t, symbol=c, streak=int(streak.at[t, c]),
                             amount=float(amount.at[t, c]), fwd=float(fwd.at[t, c]),
                             port_r=port_r))

    cv = pd.DataFrame(curve, columns=['date', 'eq', 'ret', 'n']).set_index('date')
    rets = cv['ret']
    years = (cv.index[-1] - cv.index[0]).days / 365.25
    cagr = cv['eq'].iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    mdd = float((cv['eq'] / cv['eq'].cummax() - 1).min())
    shar = float(rets.mean() / rets.std() * math.sqrt(252)) if rets.std() > 0 else 0
    trades = pd.DataFrame(rows)
    win = float((trades.fwd > 0).mean()) if len(trades) else 0
    avg = float(trades.fwd.mean()) if len(trades) else 0
    return dict(cagr=cagr * 100, mdd=mdd * 100, sharpe=shar, win=win * 100, avg=avg * 100,
                trades=len(trades), days=int((cv['n'] > 0).sum()), eq=float(cv['eq'].iloc[-1]))


def main():
    close, amount, names = load()
    print('data', close.shape, close.index.min(), close.index.max(), flush=True)
    out = []
    for maxpos in (3, 4, 5):
        for gate in (True, False):
            s = backtest(close, amount, maxpos=maxpos, gate=gate)
            s['maxpos'] = maxpos
            s['gate'] = gate
            s['oos'] = backtest(close, amount, maxpos=maxpos, gate=gate, start='2024-01-01')
            out.append(s)
            print('maxpos=%d gate=%s 全期 CAGR %.1f%% MDD %.1f%% 胜率 %.1f%% 均收益 %.2f%% 交易 %d 日 %d | OOS CAGR %.1f%% MDD %.1f%%' % (
                maxpos, gate, s['cagr'], s['mdd'], s['win'], s['avg'], s['trades'], s['days'],
                s['oos']['cagr'], s['oos']['mdd']), flush=True)
    with open(os.path.join(BASE, 'strategies', 'limitup_research.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=str)


if __name__ == '__main__':
    main()
