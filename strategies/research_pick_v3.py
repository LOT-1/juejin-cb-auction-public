# -*- coding: utf-8 -*-
"""拾贝 v3：只研究有正超额可能的“仙人指路”，并补上截图要求的“收盘回踩均线”。

同时对比：事件日收盘买、次日开盘买、次日阳线确认买、回踩 MA 买。
"""
import os
import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'data_all')


def load():
    close = pd.read_parquet(os.path.join(DATA, 'mx_close.parquet'))
    open_ = pd.read_parquet(os.path.join(DATA, 'mx_open.parquet')).reindex_like(close)
    high = pd.read_parquet(os.path.join(DATA, 'mx_high.parquet')).reindex_like(close)
    low = pd.read_parquet(os.path.join(DATA, 'mx_low.parquet')).reindex_like(close)
    amount = pd.read_parquet(os.path.join(DATA, 'mx_amount.parquet')).reindex_like(close)
    volume = pd.read_parquet(os.path.join(DATA, 'mx_volume.parquet')).reindex_like(close)
    uni = pd.read_csv(os.path.join(DATA, 'universe.csv'))
    names = dict(zip(uni.symbol, uni.name.fillna('')))
    keep = [c for c in close.columns if not c.startswith('BJSE')
            and 'ST' not in str(names.get(c, '')) and '退' not in str(names.get(c, ''))]
    return close[keep], open_[keep], high[keep], low[keep], amount[keep], volume[keep]


def summ(mask, fwd, mkt):
    vals = fwd.where(mask).stack().dropna()
    ex = fwd.sub(mkt, axis=0).where(mask).stack().dropna()
    if not len(vals):
        return dict(n=0, mean=np.nan, excess=np.nan, win=np.nan, med=np.nan)
    return dict(n=int(len(vals)), mean=float(vals.mean() * 100), med=float(vals.median() * 100),
                excess=float(ex.mean() * 100), win=float((vals > 0).mean() * 100))


def main():
    close, open_, high, low, amount, volume = load()
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    amt90p90 = amount.rolling(90).quantile(0.90)
    ret30 = close / close.shift(30) - 1
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    bull = (ma20 > ma60) & (ma20 > ma20.shift(5)) & (ma60 > ma60.shift(5))
    thr = pd.Series(0.095, index=close.columns)
    for c in close.columns:
        if c.split('.')[-1].startswith(('300', '301', '688', '689')):
            thr[c] = 0.195
    touch = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
    hist = touch.rolling(150).sum().shift(1) >= 1
    liq = (amt20 >= 5e7) & (close >= 2.0)
    fwd5 = close.shift(-5) / close - 1 - 0.002
    fwd10 = close.shift(-10) / close - 1 - 0.002
    fwd5_open = close.shift(-5) / open_.shift(-1) - 1 - 0.002
    fwd5_confirm = close.shift(-5) / close.shift(-1) - 1 - 0.002
    mkt5 = fwd5.mean(axis=1)
    mkt10 = fwd10.mean(axis=1)

    base = (amt90p90.shift(1) <= 5e8) & (ret30.shift(1).abs() <= 0.15)
    base_all = base & bull & hist
    immortal_a = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < close.shift(1)) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    holc = (open_ / close.shift(1) - 1 >= 0.02) & (close / open_ - 1 <= -0.02) & (high / low - 1 >= 0.04)
    near20 = (close / ma20 - 1).abs() <= 0.02
    near60 = (close / ma60 - 1).abs() <= 0.02
    near = near20 | near60

    print('===== 仙人指路：不同前提/买点 =====')
    configs = [
        ('amt5e8/r15/bull/hist', base_all, False),
        ('amt1e9/r15/bull/hist', (amt90p90.shift(1) <= 1e9) & (ret30.shift(1).abs() <= 0.15) & bull & hist, False),
        ('amt2e9/r15/bull/hist', (amt90p90.shift(1) <= 2e9) & (ret30.shift(1).abs() <= 0.15) & bull & hist, False),
        ('amt5e8/r20/bull/hist', (amt90p90.shift(1) <= 5e8) & (ret30.shift(1).abs() <= 0.20) & bull & hist, False),
        ('amt5e8/r15/nobull/hist', (amt90p90.shift(1) <= 5e8) & (ret30.shift(1).abs() <= 0.15) & hist, False),
        ('amt5e8/r15/bull/nohist', (amt90p90.shift(1) <= 5e8) & (ret30.shift(1).abs() <= 0.15) & bull, False),
        ('amt5e8/r15/bull/hist+near', (amt90p90.shift(1) <= 5e8) & (ret30.shift(1).abs() <= 0.15) & bull & hist, True),
        ('amt1e9/r20/bull/hist+near', (amt90p90.shift(1) <= 1e9) & (ret30.shift(1).abs() <= 0.20) & bull & hist, True),
    ]
    for name, gate, use_near in configs:
        m = immortal_a & liq & gate & close.notna() & (near if use_near else True)
        s5 = summ(m, fwd5, mkt5)
        s10 = summ(m, fwd10, mkt10)
        so = summ(m, fwd5_open, mkt5)
        sc = summ(m & (close.shift(-1) > close), fwd5_confirm, mkt5)
        print('%-28s n=%4d close5=%+.2f ex=%+.2f win=%.1f | open5=%+.2f | confirm5=%+.2f(n=%d) | h10=%+.2f' % (
            name, s5['n'], s5['mean'] or 0, s5['excess'] or 0, s5['win'] or 0,
            so['mean'] or 0, sc['mean'] or 0, sc['n'], s10['mean'] or 0))

    print('\n===== 仙人指路 分年（amt5e8/r15/bull/hist） =====')
    m = immortal_a & liq & base_all & close.notna()
    for y in range(2019, 2027):
        print(y, summ(m.loc[str(y)], fwd5.loc[str(y)], mkt5.loc[str(y)]))

    print('\n===== 高开低走：加“收盘回踩均线” =====')
    for name, gate in (('base_all', base_all), ('base_all+near', base_all & near),
                       ('amt1e9/r20+bull+hist+near', (amt90p90.shift(1) <= 1e9) & (ret30.shift(1).abs() <= 0.20) & bull & hist & near)):
        m = holc & liq & gate & close.notna()
        s5 = summ(m, fwd5, mkt5)
        so = summ(m, fwd5_open, mkt5)
        print('%-28s n=%4d close5=%+.2f ex=%+.2f win=%.1f open5=%+.2f' % (
            name, s5['n'], s5['mean'] or 0, s5['excess'] or 0, s5['win'] or 0, so['mean'] or 0))

    print('\n===== 首板炸板：回踩均线 + 次日确认 =====')
    # 事件后 1..5 日回踩 MA10/MA30 且收盘守住
    ma10 = close.rolling(10).mean()
    ma30 = close.rolling(30).mean()
    mask = (touch & (~lu if False else True))
    # 真正的首板炸板
    lu = (close.pct_change().ge(thr - 0.004)) & (amount > 0)
    first_fail = touch & (~lu) & (touch.rolling(90).sum().shift(1) == 0) & liq & base_all
    first_fail = first_fail & close.notna()
    entries = []
    dates = close.index
    for t in dates[first_fail.any(axis=1)]:
        syms = first_fail.columns[first_fail.loc[t].fillna(False).values]
        ti = close.index.get_loc(t)
        for sym in syms:
            for k in range(1, 6):
                j = ti + k
                if j >= len(dates) - 10:
                    break
                d = dates[j]
                px, f, s = close.at[d, sym], ma10.at[d, sym], ma30.at[d, sym]
                lo = low.at[d, sym]
                if any(pd.isna(x) for x in (px, f, s, lo)):
                    continue
                if lo <= f * 1.01 and px >= f * 0.985:
                    entries.append((d, sym))
                    break

    def entry_sum(entries, h):
        vals, exs = [], []
        for d, sym in entries:
            ti = close.index.get_loc(d)
            if ti + h >= len(close.index):
                continue
            r = (fwd5 if h == 5 else fwd10).at[d, sym]
            if pd.notna(r):
                vals.append(float(r))
                exs.append(float(r - (mkt5 if h == 5 else mkt10).get(d, np.nan)))
        if not vals:
            return dict(n=0, mean=np.nan, excess=np.nan, win=np.nan)
        return dict(n=len(vals), mean=float(np.mean(vals) * 100), excess=float(np.nanmean(exs) * 100),
                    win=float((np.array(vals) > 0).mean() * 100))

    print('entries', len(entries))
    print(' h5', entry_sum(entries, 5))
    print(' h10', entry_sum(entries, 10))


main()
