# coding=utf-8
"""09:30 低开承接 · 稳健性复核（P2）

上一版结论：低开>0.8% 的券，09:30 开盘买、10:00 卖，单笔 +26~70bp，t=4~8。
这一段只干四件事，确认它不是幻觉、也不是大盘 beta：
  Q1 逐月拆开看，效应是不是每个月都在（防单月行情）
  Q2 出场时点扫一遍（09:31 / 09:35 / 09:45 / 10:00 / 10:30 / 11:00 / 11:30 / 13:30 / 14:00）
  Q3 低开阈值扫一遍（-0.5 / -0.8 / -1.0 / -1.5 / -2.0 / -2.5%）
  Q4 去掉大盘：用同日全样本中位收益做基准，看超额还剩多少（alpha 还是 beta）
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0
HOLDS = [(931, '09:31'), (935, '09:35'), (945, '09:45'), (1000, '10:00'),
         (1030, '10:30'), (1100, '11:00'), (1130, '11:30'), (1330, '13:30'),
         (1400, '14:00'), (1450, '14:50')]


def build():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'c'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    cols = ['sym', 'date', 'op']
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        if len(hh) < 30:
            continue
        row = {'sym': sym, 'date': day, 'op': float(g['o'].values[0])}
        last = float(g['c'].values[-1])
        row['close'] = last
        for h, _ in HOLDS:
            i = np.searchsorted(hh, h) - 1
            if i < 0:
                i = 0
            row['c%d' % h] = float(g['c'].values[i])
        recs.append(row)
    t = pd.DataFrame(recs)
    t = t.sort_values(['sym', 'date'])
    t['prev'] = t.groupby('sym')['close'].shift(1)
    t = t.dropna(subset=['prev'])
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 1e4
    for h, _ in HOLDS:
        t['r%d' % h] = (t['c%d' % h] / t['op'] - 1.0) * 1e4 - FEE_BP
    t['mon'] = pd.to_datetime(t['date']).dt.to_period('M').astype(str)
    return t


def stat(v):
    v = np.asarray(v)
    v = v[~np.isnan(v)]
    if len(v) < 5:
        return '样本%s' % len(v)
    mu = v.mean()
    tt = mu / (v.std(ddof=1) / np.sqrt(len(v)))
    return '%+7.2fbp t=%+5.1f 胜%4.1f%%' % (mu, tt, (v > 0).mean() * 100)


def main():
    t = build()
    days = t['date'].nunique()
    print('券日 %d，%d 只，%d 日' % (len(t), t['sym'].nunique(), days))
    deep = t[t['gap'] <= -0.8 * 100]
    print('低开<=-0.8%% 基准：%d 笔，日均 %.1f 笔\n' % (len(deep), len(deep) / float(days)))

    print('=== Q1 逐月（低开<=-0.8%，卖掉时点 10:00）===')
    for m, sub in deep.groupby('mon'):
        print('  %s  %3d 笔  %s' % (m, len(sub), stat(sub['r1000'])))

    print('\n=== Q2 出场时点（低开<=-0.8%）===')
    for h, nm in HOLDS:
        print('  卖 %s  %s' % (nm, stat(deep['r%d' % h])))

    print('\n=== Q3 低开阈值（卖 10:00）===')
    for th in (0.5, 0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0):
        sub = t[t['gap'] <= -th * 100]
        print('  低开<=%.1f%%  %4d 笔 日均 %5.1f  %s'
              % (th, len(sub), len(sub) / float(days), stat(sub['r1000'])))

    print('\n=== Q4 去大盘（同日全样本中位收益作基准）===')
    for h, nm in ((931, '09:31'), (1000, '10:00')):
        base = t.groupby('date')['r%d' % h].transform('median')
        exc = t['r%d' % h] - base
        sub = t[(t['gap'] <= -0.8 * 100)]
        ex = sub['r%d' % h] - t.groupby('date')['r%d' % h].transform('median').loc[sub.index]
        print('  卖 %s  原始 %s  |  超额 %s' % (nm, stat(sub['r%d' % h]), stat(ex)))

    print('\n=== Q5 高开侧（做空替代：不买 / 用于规避）===')
    for th in (0.3, 0.5, 1.0):
        sub = t[t['gap'] >= th * 100]
        print('  高开>=%.1f%%  %4d 笔 卖10:00  %s' % (th, len(sub), stat(sub['r1000'])))

    print('\n=== Q6 与 01 情绪闸的关系：每日低开信号数 vs 次日/当日收益 ===')
    g = deep.groupby('date')['r1000'].agg(['count', 'mean'])
    print('  日均信号数 %.1f，单日信号数 5%% 分位 %.0f、95%% 分位 %.0f'
          % (g['count'].mean(), g['count'].quantile(0.05), g['count'].quantile(0.95)))
    print('  信号数多的日子（前 25%%）单笔均值 %+.1fbp；少的日子 %+.1fbp'
          % (g[g['count'] >= g['count'].quantile(0.75)]['mean'].mean(),
             g[g['count'] <= g['count'].quantile(0.25)]['mean'].mean()))


if __name__ == '__main__':
    main()