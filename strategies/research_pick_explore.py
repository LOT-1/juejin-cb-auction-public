# -*- coding: utf-8 -*-
"""拾贝模型：先做宽口径事件计数与事件日收益，不加入均线回踩条件。"""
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


def thrs(cols):
    s = pd.Series(0.095, index=cols)
    for c in cols:
        if c.split('.')[-1].startswith(('300', '301', '688', '689')):
            s[c] = 0.195
    return s


def streak(limit):
    arr = limit.fillna(False).astype(np.int8).values
    out = np.zeros_like(arr, dtype=np.int16)
    for j in range(arr.shape[1]):
        run = 0
        for i in range(arr.shape[0]):
            run = run + 1 if arr[i, j] else 0
            out[i, j] = run
    return pd.DataFrame(out, index=limit.index, columns=limit.columns)


def summarize(mask, fwd, mkt):
    vals = fwd.where(mask).stack().dropna()
    ex = fwd.sub(mkt, axis=0).where(mask).stack().dropna()
    if not len(vals):
        return 'n=0'
    return 'n=%d mean=%+.2f%% med=%+.2f%% win=%.1f%% ex=%+.2f%%' % (
        len(vals), vals.mean() * 100, vals.median() * 100, (vals > 0).mean() * 100, ex.mean() * 100)


def main():
    close, open_, high, low, amount, volume = load()
    ret = close.pct_change()
    thr = thrs(list(close.columns))
    lu = ret.ge(thr - 0.004) & (amount > 0)
    ld = ret.le(-thr + 0.004) & (amount > 0)
    tu = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
    td = low.le(close.shift(1).mul(1 - thr.sub(0.003), axis=1))
    st = streak(lu)
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    ma5 = close.rolling(5).mean()
    ma13 = close.rolling(13).mean()
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    amt90 = amount.rolling(90).median()
    rng90 = high.rolling(90).max() / low.rolling(90).min() - 1
    rng30 = high.rolling(30).max() / low.rolling(30).min() - 1
    hist_lim = lu.rolling(150).sum().shift(1)
    bull = (ma20 > ma60) & (ma20 > ma20.shift(5)) & (ma60 > ma60.shift(5))
    base = (rng90.shift(1) <= 0.30) & (rng30.shift(1) <= 0.20) & (amt90.shift(1) <= 2e8)
    base_strict = base & (hist_lim >= 1)
    liq = (amt20 >= 5e7) & (close >= 2.0)
    fwd = {n: close.shift(-n) / close - 1 - 0.002 for n in (1, 3, 5, 10)}
    mkt = {n: fwd[n].mean(axis=1) for n in fwd}

    first_fail = tu & (~lu) & (tu.rolling(90).sum().shift(1) == 0)
    first_lim = lu & (st == 1)
    second_fail = first_lim.shift(1).fillna(False) & tu & (~lu) & (volume.shift(1) < vol20.shift(1) * 1.5)
    no_prem = lu.shift(1).fillna(False) & (close < close.shift(1)) & (volume < volume.shift(1) * 1.5)
    holc = (open_ / close.shift(1) - 1 >= 0.02) & (close / open_ - 1 <= -0.02) & (high / low - 1 >= 0.04)
    immortal_a = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < close.shift(1)) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    immortal_b = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < open_) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    one_word = lu & ((high / low - 1) <= 0.010) & (st <= 3)
    ow_next = one_word.shift(1).fillna(False) & (ret <= -thr + 0.03) & (low <= close.shift(1) * (1 - thr + 0.02))

    variants = [
        ('涨停次日无溢价', no_prem),
        ('首板炸板(首次触板)', first_fail),
        ('二板炸板', second_fail),
        ('高开低走', holc),
        ('仙人指路(收盘<昨收)', immortal_a),
        ('仙人指路(收盘<开盘)', immortal_b),
        ('一字板次日跌停', ow_next),
    ]
    for tag, mask in variants:
        print('\n== %s ==' % tag)
        gate_base = base
        gate_bull = bull
        gate_strict = base_strict
        if tag in ('涨停次日无溢价', '二板炸板', '一字板次日跌停'):
            # 这几类事件在 d 日看到的异动发生在 d-1，前提要看 d-1 之前的状态
            gate_base = base.shift(1)
            gate_bull = bull.shift(1)
            gate_strict = base_strict.shift(1)
        for gate_name, gate in (('raw', liq), ('base', liq & gate_base),
                                ('base+bull', liq & gate_base & gate_bull),
                                ('base_strict+bull', liq & gate_strict & gate_bull)):
            m = mask & gate & close.notna()
            print(' ', gate_name, 'events=%d' % int(m.sum().sum()))
            for n in (1, 3, 5, 10):
                print('    h%d %s' % (n, summarize(m, fwd[n], mkt[n])))

    # 分年看最基础的两类
    for tag, mask in (('涨停次日无溢价', no_prem), ('首板炸板(首次触板)', first_fail)):
        print('\n== 分年 %s ==' % tag)
        gb = base.shift(1) if tag == '涨停次日无溢价' else base
        gu = bull.shift(1) if tag == '涨停次日无溢价' else bull
        m = mask & liq & gb & gu
        for y in range(2019, 2027):
            mm = m.loc[str(y)]
            f = fwd[5].loc[str(y)]
            print(' ', y, summarize(mm, f, mkt[5].loc[str(y)]))
    print('\nbase days', int((liq & base).sum().sum()), 'base+bull', int((liq & base & bull).sum().sum()))


main()

