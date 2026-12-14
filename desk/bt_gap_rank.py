# coding=utf-8
"""A 段选券打分：组合级复核（P4）

现行打分是 0.4×z(低开深度) + 0.4×z(5日动量) + 0.2×z(20日均额)。
但 P2/P3 已经把"低开深度"测成完美单调（-0.5%→+30bp、-2%→+87bp），
而 5 日动量的 rank IC 只有 0.048。用 0.4 的权重把一半排序权交给一个弱因子，
很可能是在把真正深的券挤出去。

这一段不看单笔，直接做**组合级**：每天按不同打分取前 N 只、等权 90%，
算日收益序列、按日 t、累计、最大回撤。这才是实盘会体验到的曲线。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0
SLIP_BP = 8.0          # 现行回测口径的滑点假设
GAP_LO, GAP_HI = -0.06, -0.004
AMT20_MIN = 2e7
P_MIN, P_MAX = 90.0, 250.0
RET1_FLOOR = -0.05


def build():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        if len(hh) < 30:
            continue
        i931 = max(0, np.searchsorted(hh, 931) - 1)
        recs.append({'sym': sym, 'date': day, 'op': float(g['o'].values[0]),
                     'c931': float(g['c'].values[i931]),
                     'close': float(g['c'].values[-1]),
                     'amt': float(g['amt'].sum())})
    t = pd.DataFrame(recs).sort_values(['sym', 'date']).reset_index(drop=True)
    g = t.groupby('sym')
    t['prev'] = g['close'].shift(1)
    t['ret1'] = g['close'].pct_change() * 100.0
    t['mom5'] = g['close'].pct_change(5) * 100.0
    t['amt20'] = g['amt'].transform(
        lambda s: s.rolling(20, min_periods=10).mean())
    t = t.dropna(subset=['prev', 'mom5', 'amt20'])
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 100.0
    t['net'] = (t['c931'] / t['op'] - 1.0) * 1e4 - FEE_BP - SLIP_BP
    return t


def zs(s):
    sd = s.std()
    return (s - s.mean()) / sd if sd and sd > 1e-12 else s * 0.0


def portfolio(t, w_gap, w_mom, w_amt, n_orders, cap=0.90, label=''):
    rows = []
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= GAP_LO * 100) & (g['gap'] <= GAP_HI * 100) &
              (g['amt20'] >= AMT20_MIN) & (g['prev'] >= P_MIN) & (g['prev'] <= P_MAX) &
              (g['ret1'] >= RET1_FLOOR * 100)]
        if len(c) == 0:
            rows.append((day, 0.0, 0))
            continue
        sc = (w_gap * zs(-c['gap']) + w_mom * zs(c['mom5']) + w_amt * zs(c['amt20']))
        pick = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        rows.append((day, pick['net'].mean() * cap / 100.0, len(pick)))
    s = pd.DataFrame(rows, columns=['date', 'ret', 'n'])
    v = s['ret'].values
    mu, sd = v.mean(), v.std(ddof=1)
    tt = mu / (sd / np.sqrt(len(v)))
    cum = np.cumprod(1 + v / 100.0)
    peak = np.maximum.accumulate(cum)
    dd = ((cum / peak) - 1).min() * 100
    print('%-34s 日均 %+.4f%%  年化 %+6.1f%%  t=%+5.2f  日胜率 %4.1f%%  回撤 %5.2f%%  '
          '日均只数 %4.1f  累计 %+6.1f%%'
          % (label, mu, mu * 244, tt, (v > 0).mean() * 100, dd, s['n'].mean(),
             (cum[-1] - 1) * 100))


def main():
    t = build()
    print('券日 %d，%d 只，%d 日' % (len(t), t['sym'].nunique(), t['date'].nunique()))
    print('候选（低开 -0.6%%~-6%%、流动性/价格/跌幅过滤后）日均 %.1f 只\n'
          % (t[(t['gap'] >= GAP_LO * 100) & (t['gap'] <= GAP_HI * 100) &
               (t['amt20'] >= AMT20_MIN) & (t['prev'] >= P_MIN) & (t['prev'] <= P_MAX) &
               (t['ret1'] >= RET1_FLOOR * 100)].groupby('date').size().mean()))
    portfolio(t, 0.4, 0.4, 0.2, 6, label='现行 0.4/0.4/0.2 × 6 只')
    portfolio(t, 1.0, 0.0, 0.0, 6, label='纯低开深度 × 6 只')
    portfolio(t, 0.8, 0.0, 0.2, 6, label='0.8 低开 + 0.2 均额 × 6 只')
    portfolio(t, 0.7, 0.0, 0.3, 6, label='0.7 低开 + 0.3 均额 × 6 只')
    portfolio(t, 1.0, 0.0, 0.0, 8, label='纯低开深度 × 8 只')
    portfolio(t, 1.0, 0.0, 0.0, 10, label='纯低开深度 × 10 只')
    portfolio(t, 0.7, 0.0, 0.3, 8, label='0.7 低开 + 0.3 均额 × 8 只')
    portfolio(t, 0.4, 0.4, 0.2, 10, label='现行打分 × 10 只')
    print()
    portfolio(t, 1.0, 0.0, 0.0, 6, cap=1.0, label='纯低开深度 × 6 只（100% 敞口）')


if __name__ == '__main__':
    main()