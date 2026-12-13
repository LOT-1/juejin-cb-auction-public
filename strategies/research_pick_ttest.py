# -*- coding: utf-8 -*-
"""给拾贝 v2 的 5 日收益补 t 统计量，判断是否只是样本噪声。"""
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


def stat(mask, fwd, mkt):
    vals = fwd.where(mask).stack().dropna()
    ex = fwd.sub(mkt, axis=0).where(mask).stack().dropna()
    if len(vals) < 2:
        return dict(n=len(vals), mean=np.nan, t=np.nan, excess=np.nan, ex_t=np.nan)
    t = vals.mean() / (vals.std(ddof=1) / np.sqrt(len(vals)))
    et = ex.mean() / (ex.std(ddof=1) / np.sqrt(len(ex)))
    return dict(n=int(len(vals)), mean=float(vals.mean() * 100), t=float(t),
                excess=float(ex.mean() * 100), ex_t=float(et))


def main():
    close, open_, high, low, amount, volume = load()
    ret = close.pct_change()
    thr = thrs(list(close.columns))
    lu = ret.ge(thr - 0.004) & (amount > 0)
    tu = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
    st = streak(lu)
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    amt90p90 = amount.rolling(90).quantile(0.90)
    ret30 = close / close.shift(30) - 1
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    bull = (ma20 > ma60) & (ma20 > ma20.shift(5)) & (ma60 > ma60.shift(5))
    hist = tu.rolling(150).sum().shift(1) >= 1
    liq = (amt20 >= 5e7) & (close >= 2.0)
    base = (amt90p90.shift(1) <= 5e8) & (ret30.shift(1).abs() <= 0.15) & bull & hist
    no_prem = (lu.shift(1).fillna(False) & (close < close.shift(1))
               & (volume < volume.shift(1) * 1.5))
    first_fail = tu & (~lu) & (tu.rolling(90).sum().shift(1) == 0)
    second_fail = ((lu & (st == 1)).shift(1).fillna(False) & tu & (~lu)
                   & (tu.rolling(90).sum().shift(2) == 0)
                   & (volume.shift(1) < vol20.shift(1) * 1.5))
    holc = (open_ / close.shift(1) - 1 >= 0.02) & (close / open_ - 1 <= -0.02) & (high / low - 1 >= 0.04)
    immortal = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                & (close < close.shift(1)) & (((high - low) / close.shift(1)) >= 0.06)
                & (volume < vol20 * 1.2))
    one_word = lu & ((high / low - 1) <= 0.010) & (st <= 3)
    ow_next = (one_word.shift(1).fillna(False) & (ret <= -thr + 0.03)
               & (low <= close.shift(1) * (1 - thr + 0.02)))
    fwd5 = close.shift(-5) / close - 1 - 0.002
    mkt5 = fwd5.mean(axis=1)
    patterns = [
        ('涨停次日无溢价', no_prem, True),
        ('首板炸板', first_fail, False),
        ('二板炸板', second_fail, True),
        ('高开低走', holc, False),
        ('仙人指路', immortal, False),
        ('一字板次日跌停', ow_next, True),
    ]
    out = {}
    for tag, mask, shifted in patterns:
        gb = base.shift(1) if shifted else base
        m = mask & liq & gb & close.notna()
        out[tag] = stat(m, fwd5, mkt5)
    print(out)
    import json
    with open(os.path.join(BASE, 'strategies', 'pick_pattern_stats.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


main()
