# -*- coding: utf-8 -*-
"""拾贝 v2：按“90日低换手 + 近30日累计涨跌幅<15% + 均线多头 + 150日有涨停/炸板”
重建前提，不用90日高低点区间（截图没有要求价格必须窄幅横盘）。

换手率不可得，用成交额 90 日 90 分位 <=5 亿做代理；市值<200亿只在实盘阶段过滤。
"""
import json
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
        return dict(n=0, mean=np.nan, med=np.nan, win=np.nan, excess=np.nan)
    return dict(n=int(len(vals)), mean=float(vals.mean() * 100),
                med=float(vals.median() * 100), win=float((vals > 0).mean() * 100),
                excess=float(ex.mean() * 100))


def main():
    close, open_, high, low, amount, volume = load()
    ret = close.pct_change()
    thr = thrs(list(close.columns))
    lu = ret.ge(thr - 0.004) & (amount > 0)
    ld = ret.le(-thr + 0.004) & (amount > 0)
    tu = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
    td = low.le(close.shift(1).mul(1 - thr.sub(0.003), axis=1))
    st = streak(lu)
    ma5 = close.rolling(5).mean()
    ma10 = close.rolling(10).mean()
    ma13 = close.rolling(13).mean()
    ma20 = close.rolling(20).mean()
    ma30 = close.rolling(30).mean()
    ma60 = close.rolling(60).mean()
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    amt90p90 = amount.rolling(90).quantile(0.90)
    ret30 = close / close.shift(30) - 1
    bull = (ma20 > ma60) & (ma20 > ma20.shift(5)) & (ma60 > ma60.shift(5))
    hist = tu.rolling(150).sum().shift(1) >= 1
    liq = (amt20 >= 5e7) & (close >= 2.0)
    # 前提：低换手代理 + 近30日涨跌幅<15% + 均线多头 + 150日有异动
    base = (amt90p90.shift(1) <= 5e8) & (ret30.shift(1).abs() <= 0.15)
    base_all = base & bull & hist

    first_fail = tu & (~lu) & (tu.rolling(90).sum().shift(1) == 0)
    first_lim = lu & (st == 1)
    second_fail = (first_lim.shift(1).fillna(False) & tu & (~lu)
                   & (tu.rolling(90).sum().shift(2) == 0)
                   & (volume.shift(1) < vol20.shift(1) * 1.5))
    no_prem = (lu.shift(1).fillna(False) & (close < close.shift(1))
               & (volume < volume.shift(1) * 1.5))
    holc = (open_ / close.shift(1) - 1 >= 0.02) & (close / open_ - 1 <= -0.02) & (high / low - 1 >= 0.04)
    immortal_a = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < close.shift(1)) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    immortal_b = ((open_ / close.shift(1) - 1 >= 0.03) & (high / open_ - 1 >= 0.02)
                  & (close < open_) & (((high - low) / close.shift(1)) >= 0.06)
                  & (volume < vol20 * 1.2))
    one_word = lu & ((high / low - 1) <= 0.010) & (st <= 3)
    ow_next = (one_word.shift(1).fillna(False) & (ret <= -thr + 0.03)
               & (low <= close.shift(1) * (1 - thr + 0.02)))

    fwd = {n: close.shift(-n) / close - 1 - 0.002 for n in (1, 3, 5, 10)}
    mkt = {n: fwd[n].mean(axis=1) for n in fwd}
    variants = [
        ('涨停次日无溢价', no_prem, True),
        ('首板炸板', first_fail, False),
        ('二板炸板', second_fail, True),
        ('高开低走', holc, False),
        ('仙人指路(收盘<昨收)', immortal_a, False),
        ('仙人指路(收盘<开盘)', immortal_b, False),
        ('一字板次日跌停', ow_next, True),
    ]
    report = {'range': [str(close.index.min().date()), str(close.index.max().date())],
              'n_stock': int(close.shape[1]), 'patterns': {}}
    for tag, mask, shifted in variants:
        print('\n== %s ==' % tag)
        gb = base_all.shift(1) if shifted else base_all
        m = mask & liq & gb & close.notna()
        print('events=%d' % int(m.sum().sum()))
        for n in (1, 3, 5, 10):
            print(' h%d %s' % (n, summarize(m, fwd[n], mkt[n])))
        report['patterns'][tag] = {'events': int(m.sum().sum()),
                                   **{'h%d' % n: summarize(m, fwd[n], mkt[n]) for n in (1, 3, 5, 10)}}

    # 只对样本足够的形态做均线回踩：把事件后 1..5 日的“回踩且收盘守住”作为买点
    def pullback_entries(mask, fast, slow):
        out = []
        dates = close.index
        for t in dates[mask.any(axis=1)]:
            syms = mask.columns[mask.loc[t].fillna(False).values]
            if not len(syms):
                continue
            ti = close.index.get_loc(t)
            for sym in syms:
                for k in range(1, 6):
                    j = ti + k
                    if j >= len(dates) - 10:
                        break
                    d = dates[j]
                    px, f, s, lo = close.at[d, sym], fast.at[d, sym], slow.at[d, sym], low.at[d, sym]
                    if any(pd.isna(x) for x in (px, f, s, lo)):
                        continue
                    if lo <= f * 1.01 and px >= f * 0.985:
                        out.append((d, sym, 'fast'))
                        break
                    if lo <= s * 1.01 and px >= s * 0.985:
                        out.append((d, sym, 'slow'))
                        break
        return out

    def summarize_entries(entries, h):
        vals, exs = [], []
        for d, sym, _ in entries:
            ti = close.index.get_loc(d)
            if ti + h >= len(close.index):
                continue
            r = fwd[h].at[d, sym]
            if pd.notna(r):
                vals.append(float(r))
                exs.append(float(r - mkt[h].get(d, np.nan)))
        if not vals:
            return dict(n=0, mean=np.nan, excess=np.nan, win=np.nan)
        return dict(n=len(vals), mean=float(np.mean(vals) * 100),
                    excess=float(np.nanmean(exs) * 100), win=float((np.array(vals) > 0).mean() * 100))

    print('\n== 回踩均线买入（事件后1-5日） ==')
    for tag, mask, shifted in variants:
        gb = base_all.shift(1) if shifted else base_all
        m = mask & liq & gb & close.notna()
        if m.sum().sum() < 30:
            continue
        print('\n', tag)
        for fn, sn, fast, slow in (('5/13', 5, ma5, ma13), ('10/30', 10, ma10, ma30), ('20/60', 20, ma20, ma60)):
            entries = pullback_entries(m, fast, slow)
            s5 = summarize_entries(entries, 5)
            s10 = summarize_entries(entries, 10)
            print('  %s h5 n=%d mean=%+.2f ex=%+.2f win=%.1f | h10 n=%d mean=%+.2f ex=%+.2f win=%.1f' % (
                fn, s5['n'], s5['mean'] or 0, s5['excess'] or 0, s5['win'] or 0,
                s10['n'], s10['mean'] or 0, s10['excess'] or 0, s10['win'] or 0))

    out = os.path.join(BASE, 'strategies', 'pick_pattern_v2.json')
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print('\nsaved', out)


main()
