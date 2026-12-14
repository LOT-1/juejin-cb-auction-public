# coding=utf-8
"""全天触价网：把 B 段的 13:05 起点放开到全天，看"持续交易"到底值不值。

背景：02 现在只在 13:05-14:40 开触价网，用户反复问"为什么盘中不持续交易"。
此前只验证过 13:05 起点；这里把起点分别放到 09:35 / 10:00 / 11:00 / 13:05，
其余口径完全按实盘可执行：
    - 当日首次触价（15 秒扫描 → 分钟线近似），每券每日一次
    - 每日最多 3 笔（账户级），持 10 分钟
    - 1bp/边佣金（券商表）、单边滑点 2bp
    - 选券过滤与实盘 _universe 一致：20 日均额≥2000 万、昨日振幅≤20%、昨收 80-250

用法： python bt_grid_allday.py
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 1.0
SLIP_BP = 2.0
HOLD = 10
MAX_PER_DAY = 3
AMT20_MIN = 2e7
RANGE_MAX = 0.20
PRICE_MIN, PRICE_MAX = 80.0, 250.0
STARTS = [(9, 35), (10, 0), (11, 0), (13, 5)]
THRESHOLDS = [0.035, 0.045, 0.055, 0.065]


def load():
    df = pd.read_parquet(P, columns=['sym', 'date', 'mi', 'hhmm', 'o', 'h', 'l', 'c', 'amt'])
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values(['sym', 'date', 'mi']).reset_index(drop=True)
    g = df.groupby(['sym', 'date'])
    daily = g.agg(close=('c', 'last'), hi=('h', 'max'), lo=('l', 'min'), amt=('amt', 'sum')).reset_index()
    daily['range'] = daily['hi'] / daily['lo'] - 1.0
    daily = daily.sort_values(['sym', 'date'])
    daily['pre_close'] = daily.groupby('sym')['close'].shift(1)
    daily['amt20'] = daily.groupby('sym')['amt'].transform(
        lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    daily['range_prev'] = daily.groupby('sym')['range'].shift(1)
    d = daily.dropna(subset=['pre_close', 'amt20', 'range_prev'])
    d = d[(d['amt20'] >= AMT20_MIN) & (d['range_prev'] <= RANGE_MAX)
          & (d['pre_close'] >= PRICE_MIN) & (d['pre_close'] <= PRICE_MAX)]
    return df, d[['sym', 'date', 'pre_close']]


def run(df, uni, start_hm, x):
    win = df[(df['hhmm'] >= start_hm) & (df['hhmm'] <= 1440)].merge(
        uni, on=['sym', 'date'], how='inner')
    win['mkt'] = np.where(win['sym'].str.startswith('SHSE'), 'SH', 'SZ')
    thr = win['pre_close'] * (1.0 - x)
    hit = win[win['l'] <= thr].copy()
    if hit.empty:
        return None
    hit['entry'] = np.minimum(hit['o'], thr[hit.index])
    rows = hit.sort_values(['sym', 'date', 'mi']).drop_duplicates(['sym', 'date'], keep='first')
    rows = rows.sort_values(['date', 'mi']).groupby('date').head(MAX_PER_DAY)
    key = win.set_index(['sym', 'date', 'mi'])['c']
    idx = pd.MultiIndex.from_arrays([rows['sym'], rows['date'], rows['mi'] + HOLD])
    exit_px = key.reindex(idx).values
    ok = ~np.isnan(exit_px)
    rows, exit_px = rows[ok], exit_px[ok]
    if rows.empty:
        return None
    entry = rows['entry'].values.astype(float)
    net = (exit_px - entry) / entry * 1e4 - 2.0 * SLIP_BP - 2.0 * FEE_BP
    rows = rows.assign(net=net)
    out = []
    for mkt, gg in rows.groupby('mkt'):
        n = len(gg)
        mu = gg['net'].mean()
        t = mu / (gg['net'].std(ddof=1) / np.sqrt(n)) if n > 1 else np.nan
        out.append((mkt, n, n / gg['date'].nunique(), mu, t))
    return out, len(rows), rows['net'].mean()


def main():
    df, uni = load()
    print('分钟线 %d 行；可交易券-日 %d 个' % (len(df), len(uni)))
    for sh, sm in STARTS:
        hm = sh * 100 + sm
        print('\n===== 起点 %02d:%02d，持 %d 分钟，每日最多 %d 笔 =====' % (sh, sm, HOLD, MAX_PER_DAY))
        for x in THRESHOLDS:
            r = run(df, uni, hm, x)
            if not r:
                print('  %4.1f%%  无样本' % (x * 100))
                continue
            rows, n, mu = r
            s = '  '.join('%s %d笔/%.2f日均 %+.1fbp(t=%+.2f)' % (m, c, p, mm, tt)
                          for m, c, p, mm, tt in rows)
            print('  %4.1f%%  合计 %4d 笔  %s' % (x * 100, n, s))


if __name__ == '__main__':
    main()
