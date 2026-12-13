# -*- coding: utf-8 -*-
"""拾贝短线模型的可验证部分：把截图里的 5 类异动 + 均线回踩做成事件研究。

数据：2019-2026 全市场前复权 OHLC + 成交额，剔除 ST/BJSE。
口径：
- 20% 板按 19.5%，主板按 9.5% 识别涨跌停；
- 没有流通股本/换手率，所以“地量”用成交额 90 日中位数代理，市值 <200 亿
  只在实盘候选阶段用东财 ltsz 过滤，历史回测不做市值硬过滤；
- 买入假设：回踩均线当天收盘买入（盘中已知 low/close 后才确认），
  或异动当天收盘买入；卖出为 N 日后的收盘，成本双边 0.2%；
- 只做事件研究，不是组合回测，不能直接当收益率承诺。
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'data_all')
COST = 0.002


def load():
    close = pd.read_parquet(os.path.join(DATA, 'mx_close.parquet'))
    open_ = pd.read_parquet(os.path.join(DATA, 'mx_open.parquet')).reindex_like(close)
    high = pd.read_parquet(os.path.join(DATA, 'mx_high.parquet')).reindex_like(close)
    low = pd.read_parquet(os.path.join(DATA, 'mx_low.parquet')).reindex_like(close)
    amount = pd.read_parquet(os.path.join(DATA, 'mx_amount.parquet')).reindex_like(close)
    volume = pd.read_parquet(os.path.join(DATA, 'mx_volume.parquet')).reindex_like(close)
    uni = pd.read_csv(os.path.join(DATA, 'universe.csv'))
    names = dict(zip(uni.symbol, uni.name.fillna('')))
    keep = [c for c in close.columns
            if not c.startswith('BJSE')
            and 'ST' not in str(names.get(c, ''))
            and '退' not in str(names.get(c, ''))]
    return close[keep], open_[keep], high[keep], low[keep], amount[keep], volume[keep], names


def thrs(cols):
    s = pd.Series(0.095, index=cols)
    for c in cols:
        code = c.split('.')[-1]
        if code.startswith(('300', '301', '688', '689')):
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


def stats(vals):
    vals = pd.Series(vals).replace([np.inf, -np.inf], np.nan).dropna()
    if not len(vals):
        return dict(n=0, mean=np.nan, med=np.nan, win=np.nan, excess=np.nan)
    return dict(n=int(len(vals)), mean=float(vals.mean() * 100),
                med=float(vals.median() * 100),
                win=float((vals > 0).mean() * 100), excess=np.nan)


def main():
    close, open_, high, low, amount, volume, names = load()
    ret = close.pct_change()
    thr = thrs(list(close.columns))
    limit_up = ret.ge(thr - 0.004) & (amount > 0)
    limit_down = ret.le(-thr + 0.004) & (amount > 0)
    touch_up = high.ge(close.shift(1).mul(1 + thr.sub(0.003), axis=1))
    touch_dn = low.le(close.shift(1).mul(1 - thr.sub(0.003), axis=1))
    up_streak = streak(limit_up)
    ma5 = close.rolling(5).mean()
    ma10 = close.rolling(10).mean()
    ma13 = close.rolling(13).mean()
    ma20 = close.rolling(20).mean()
    ma30 = close.rolling(30).mean()
    ma60 = close.rolling(60).mean()
    ma100 = close.rolling(100).mean()
    vol20 = volume.rolling(20).mean()
    amt20 = amount.rolling(20).mean()
    amt90 = amount.rolling(90).median()
    rng90 = high.rolling(90).max() / low.rolling(90).min() - 1
    rng30 = high.rolling(30).max() / low.rolling(30).min() - 1
    hist_lim = limit_up.rolling(150).sum().shift(1)
    bull20_60 = (ma20 > ma60) & (ma20 > ma20.shift(5)) & (ma60 > ma60.shift(5))
    liq = (amt20 >= 5e7) & (close >= 2.0)
    base = (rng90.shift(1) <= 0.30) & (rng30.shift(1) <= 0.20) & (amt90.shift(1) <= 2e8)
    base_strict = base & (hist_lim >= 1)

    # 事件掩码
    ev = {}
    ev['涨停次日无溢价'] = (limit_up.shift(1).fillna(False)
                          & (close < close.shift(1))
                          & (volume < volume.shift(1) * 1.5)
                          & base_strict & bull20_60)
    first = limit_up & (up_streak == 1) & base & bull20_60
    ev['首板炸板'] = touch_up & (~limit_up) & base & bull20_60
    ev['二板炸板'] = (first.shift(1).fillna(False) & touch_up & (~limit_up)
                      & (volume.shift(1) < vol20.shift(1) * 1.5) & bull20_60)
    ev['高开低走'] = ((open_ / close.shift(1) - 1 >= 0.02)
                     & (close / open_ - 1 <= -0.02)
                     & (high / low - 1 >= 0.04)
                     & bull20_60 & base)
    ev['仙人指路'] = ((open_ / close.shift(1) - 1 >= 0.03)
                     & (high / open_ - 1 >= 0.02)
                     & (close < close.shift(1))
                     & (((high - low) / close.shift(1)) >= 0.06)
                     & (volume < vol20 * 1.2) & bull20_60 & base)
    one_word = limit_up & ((high / low - 1) <= 0.010) & (up_streak <= 3)
    ev['一字板次日跌停'] = (one_word.shift(1).fillna(False)
                           & (ret <= -thr + 0.03)
                           & (low <= close.shift(1) * (1 - thr + 0.02))
                           & base & bull20_60)

    # 全市场同日基准（等权），用于算超额
    fwd = {n: close.shift(-n) / close - 1 - COST for n in (3, 5, 10)}
    mkt = {n: fwd[n].mean(axis=1) for n in fwd}

    def entry_pullback(mask, fast, slow):
        """事件后 1..5 日内，回踩快线/慢线且收盘守住，收盘买入。"""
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
                    px = close.at[d, sym]
                    f = fast.at[d, sym]
                    s = slow.at[d, sym]
                    lo = low.at[d, sym]
                    if pd.isna(px) or pd.isna(f) or pd.isna(s) or pd.isna(lo):
                        continue
                    if lo <= f * 1.01 and px >= f * 0.985:
                        out.append((d, sym, 'fast'))
                        break
                    if lo <= s * 1.01 and px >= s * 0.985:
                        out.append((d, sym, 'slow'))
                        break
        return out

    def entry_same_day(mask):
        out = []
        for t in close.index[mask.any(axis=1)]:
            syms = mask.columns[mask.loc[t].fillna(False).values]
            for sym in syms:
                px = close.at[t, sym]
                if not pd.isna(px):
                    out.append((t, sym, 'same'))
        return out

    def summarize(entries, horizon=5):
        rows = []
        for d, sym, kind in entries:
            ti = close.index.get_loc(d)
            if ti + horizon >= len(close.index):
                continue
            r = fwd[horizon].at[d, sym]
            if pd.isna(r):
                continue
            rows.append(dict(date=d, symbol=sym, kind=kind,
                             ret=float(r), excess=float(r - mkt[horizon].get(d, np.nan))))
        df = pd.DataFrame(rows)
        if not len(df):
            return dict(n=0, mean=np.nan, med=np.nan, win=np.nan, excess=np.nan)
        return dict(n=int(len(df)), mean=float(df.ret.mean() * 100),
                    med=float(df.ret.median() * 100),
                    win=float((df.ret > 0).mean() * 100),
                    excess=float(df.excess.mean() * 100))

    report = {'range': [str(close.index.min().date()), str(close.index.max().date())],
              'n_stock': int(close.shape[1]), 'base_days': int(base.sum().sum()),
              'patterns': {}}
    pairs = [(5, 13), (10, 30), (20, 60)]
    for name, mask in ev.items():
        report['patterns'][name] = {'events': int(mask.sum().sum())}
        for fastn, slown in pairs:
            if fastn == 5:
                fast = ma5
            elif fastn == 10:
                fast = ma10
            else:
                fast = ma20
            slow = ma13 if slown == 13 else (ma30 if slown == 30 else ma60)
            entries = entry_pullback(mask, fast, slow)
            report['patterns'][name]['ma%d_%d' % (fastn, slown)] = {
                'h5': summarize(entries, 5), 'h10': summarize(entries, 10)}
        # 当天买入的异动
        if name in ('高开低走', '仙人指路'):
            entries = entry_same_day(mask)
            report['patterns'][name]['same_day'] = {'h5': summarize(entries, 5), 'h10': summarize(entries, 10)}

    out = os.path.join(BASE, 'strategies', 'pick_pattern_research.json')
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    print('saved', out)


if __name__ == '__main__':
    main()
