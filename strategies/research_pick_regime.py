# -*- coding: utf-8 -*-
"""拾贝异动的市场情绪条件：按当日涨停家数/最高板分组，看5日超额。"""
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
        return dict(n=0, mean=np.nan, excess=np.nan, win=np.nan)
    return dict(n=int(len(vals)), mean=float(vals.mean() * 100), excess=float(ex.mean() * 100),
                win=float((vals > 0).mean() * 100))


def main():
    close, open_, high, low, amount, volume = load()
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    immortal_a = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < close.shift(1)) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    no_prem = (close.pct_change().shift(1).ge(0.095) & (close < close.shift(1))
               & (volume < volume.shift(1) * 1.5))
    holc = (open_ / close.shift(1) - 1 >= 0.02) & (close / open_ - 1 <= -0.02) & (high / low - 1 >= 0.04)
    fwd5 = close.shift(-5) / close - 1 - 0.002
    mkt5 = fwd5.mean(axis=1)
    ladder = pd.read_csv(os.path.join(DATA, 'ladder.csv'), parse_dates=['eob']).set_index('eob')
    regime = ladder.reindex(close.index).ffill()
    liq = (amt20 >= 5e7) & (close >= 2.0)

    for tag, mask in (('仙人指路(收盘<昨收)', immortal_a), ('涨停次日无溢价', no_prem), ('高开低走', holc)):
        print('\n', tag)
        m = mask & liq & close.notna()
        for lo, hi in ((0, 20), (20, 40), (40, 60), (60, 80), (80, 120), (120, 999)):
            cond = ((regime.limit_all >= lo) & (regime.limit_all < hi)).values[:, None]
            s = summ(m & cond, fwd5, mkt5)
            print('  涨停 %3d-%3d: n=%4d mean=%+.2f ex=%+.2f win=%.1f' % (lo, hi, s['n'], s['mean'] or 0, s['excess'] or 0, s['win'] or 0))
        for lo in (1, 3, 5, 7):
            cond = (regime.max_streak >= lo).values[:, None]
            s = summ(m & cond, fwd5, mkt5)
            print('  最高板>=%d: n=%4d mean=%+.2f ex=%+.2f win=%.1f' % (lo, s['n'], s['mean'] or 0, s['excess'] or 0, s['win'] or 0))


main()
