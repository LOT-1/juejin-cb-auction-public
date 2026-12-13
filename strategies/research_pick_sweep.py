# -*- coding: utf-8 -*-
"""拾贝模型参数敏感性：重点检验“仙人指路/高开低走”在放宽前提后是否稳定。

只做事件日买入的 fwd5，不加入均线回踩，避免把“回踩确认”与“事件本身”混在一起。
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


def summarize(mask, fwd, mkt):
    vals = fwd.where(mask).stack().dropna()
    ex = fwd.sub(mkt, axis=0).where(mask).stack().dropna()
    if not len(vals):
        return dict(n=0, mean=np.nan, excess=np.nan, win=np.nan)
    return dict(n=int(len(vals)), mean=float(vals.mean() * 100),
                excess=float(ex.mean() * 100), win=float((vals > 0).mean() * 100))


def main():
    close, open_, high, low, amount, volume = load()
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    amt90 = amount.rolling(90).median()
    amt250 = amount.rolling(250).median()
    rng90 = high.rolling(90).max() / low.rolling(90).min() - 1
    rng30 = high.rolling(30).max() / low.rolling(30).min() - 1
    close30 = close / close.shift(30) - 1
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    bull = (ma20 > ma60) & (ma20 > ma20.shift(5)) & (ma60 > ma60.shift(5))
    liq = (amt20 >= 5e7) & (close >= 2.0)
    fwd5 = close.shift(-5) / close - 1 - 0.002
    fwd5_open = close.shift(-5) / open_.shift(-1) - 1 - 0.002
    mkt5 = fwd5.mean(axis=1)

    immortal_a = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < close.shift(1)) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    immortal_b = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < open_) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    holc = (open_ / close.shift(1) - 1 >= 0.02) & (close / open_ - 1 <= -0.02) & (high / low - 1 >= 0.04)

    configs = [
        ('2e8/30/20', 2e8, 0.30, 0.20, True, True),
        ('5e8/30/20', 5e8, 0.30, 0.20, True, True),
        ('1e9/30/20', 1e9, 0.30, 0.20, True, True),
        ('2e9/30/20', 2e9, 0.30, 0.20, True, True),
        ('no_amt/30/20', None, 0.30, 0.20, True, True),
        ('1e9/40/25', 1e9, 0.40, 0.25, True, True),
        ('1e9/50/30', 1e9, 0.50, 0.30, True, True),
        ('1e9/30/20_nobull', 1e9, 0.30, 0.20, False, True),
        ('1e9/30/20_nohist', 1e9, 0.30, 0.20, True, False),
    ]

    for tag, mask in (('仙人指路(收盘<昨收)', immortal_a), ('仙人指路(收盘<开盘)', immortal_b), ('高开低走', holc)):
        print('\n== %s ==' % tag)
        print('%-24s %6s %8s %8s %8s %8s' % ('cfg', 'events', 'close_m', 'open_m', 'excess', 'win'))
        for name, amt_cap, r90, r30, use_bull, use_hist in configs:
            base = (rng90.shift(1) <= r90) & (rng30.shift(1) <= r30)
            if amt_cap is not None:
                base &= amt90.shift(1) <= amt_cap
            if use_bull:
                base &= bull
            if use_hist:
                # 近 150 日有涨停或炸板：用最高价触板代理
                thr = pd.Series(0.095, index=close.columns)
                for c in close.columns:
                    if c.split('.')[-1].startswith(('300', '301', '688', '689')):
                        thr[c] = 0.195
                touch = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
                base &= touch.rolling(150).sum().shift(1) >= 1
            m = mask & liq & base & close.notna()
            s1 = summarize(m, fwd5, mkt5)
            s2 = summarize(m, fwd5_open, mkt5)
            print('%-24s %6d %8.2f %8.2f %8.2f %8.1f' % (
                name, s1['n'], s1['mean'], s2['mean'], s1['excess'], s1['win']))

    # 仙人指路 分年（放宽到 1e9/40/25、多头、150日异动）
    print('\n== 仙人指路 分年（1e9/40/25 + bull + hist） ==')
    thr = pd.Series(0.095, index=close.columns)
    for c in close.columns:
        if c.split('.')[-1].startswith(('300', '301', '688', '689')):
            thr[c] = 0.195
    touch = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
    base = ((rng90.shift(1) <= 0.40) & (rng30.shift(1) <= 0.25)
            & (amt90.shift(1) <= 1e9) & bull & (touch.rolling(150).sum().shift(1) >= 1))
    for tag, mask in (('收盘<昨收', immortal_a), ('收盘<开盘', immortal_b)):
        m = mask & liq & base & close.notna()
        print(tag)
        for y in range(2019, 2027):
            s = summarize(m.loc[str(y)], fwd5.loc[str(y)], mkt5.loc[str(y)])
            print(' ', y, s)


main()
