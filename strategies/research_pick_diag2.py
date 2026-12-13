# -*- coding: utf-8 -*-
"""诊断二：用收盘价区间/30日累计涨跌幅替代高低点区间，看前提与异动是否兼容。"""
import os
import pandas as pd
import numpy as np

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


def main():
    close, open_, high, low, amount, volume = load()
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    amt90 = amount.rolling(90).median()
    crng90 = close.rolling(90).max() / close.rolling(90).min() - 1
    crng30 = close.rolling(30).max() / close.rolling(30).min() - 1
    ret30 = close / close.shift(30) - 1
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    bull = (ma20 > ma60) & (ma20 > ma20.shift(5)) & (ma60 > ma60.shift(5))
    liq = (amt20 >= 5e7) & (close >= 2.0)
    immortal = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                & (close < open_) & (((high - low) / close.shift(1)) >= 0.06)
                & (volume < vol20 * 1.2))
    thr = pd.Series(0.095, index=close.columns)
    for c in close.columns:
        if c.split('.')[-1].startswith(('300', '301', '688', '689')):
            thr[c] = 0.195
    touch = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
    hist = touch.rolling(150).sum().shift(1) >= 1
    m = immortal & liq & close.notna()
    print('events liq', int(m.sum().sum()))
    conds = {
        'crng90<=.25': crng90.shift(1) <= 0.25,
        'crng90<=.30': crng90.shift(1) <= 0.30,
        'crng90<=.40': crng90.shift(1) <= 0.40,
        'crng30<=.15': crng30.shift(1) <= 0.15,
        'ret30abs<=.15': ret30.shift(1).abs() <= 0.15,
        'amt90<=1e8': amt90.shift(1) <= 1e8,
        'amt90<=5e8': amt90.shift(1) <= 5e8,
        'amt90<=1e9': amt90.shift(1) <= 1e9,
        'bull': bull,
        'hist': hist,
    }
    for name, cond in conds.items():
        print('%-16s %6d / %6d' % (name, int((m & cond).sum().sum()), int(m.sum().sum())))
    combos = {
        'crng90+ret30': (crng90.shift(1) <= 0.30) & (ret30.shift(1).abs() <= 0.15),
        '+amt': (crng90.shift(1) <= 0.30) & (ret30.shift(1).abs() <= 0.15) & (amt90.shift(1) <= 1e9),
        '+bull': (crng90.shift(1) <= 0.30) & (ret30.shift(1).abs() <= 0.15) & (amt90.shift(1) <= 1e9) & bull,
        '+hist': (crng90.shift(1) <= 0.30) & (ret30.shift(1).abs() <= 0.15) & (amt90.shift(1) <= 1e9) & bull & hist,
        'loose': (crng90.shift(1) <= 0.40) & (ret30.shift(1).abs() <= 0.20) & (amt90.shift(1) <= 2e9) & bull & hist,
    }
    for name, cond in combos.items():
        print('combo %-16s %6d / %6d' % (name, int((m & cond).sum().sum()), int(m.sum().sum())))


main()
