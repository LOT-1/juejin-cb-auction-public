# coding=utf-8
"""按日聚合复核出场时点（P3）

P2 的单笔 t 值把同一天多只券当成独立样本，实际它们高度相关（同涨同跌）。
真正决定实盘曲线的，是"每天这一篮子"的收益序列。这里按日聚合成 108 个观测再算 t，
并给出日收益的分布、最差日、以及持有到 10:30 相对 09:31 的增量是否稳定。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0
HOLDS = [(931, '09:31'), (935, '09:35'), (945, '09:45'), (1000, '10:00'),
         (1030, '10:30'), (1100, '11:00'), (1130, '11:30'), (1330, '13:30')]


def build():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'c'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        if len(hh) < 30:
            continue
        r = {'sym': sym, 'date': day, 'op': float(g['o'].values[0]),
             'close': float(g['c'].values[-1])}
        for h, _ in HOLDS:
            i = max(0, np.searchsorted(hh, h) - 1)
            r['c%d' % h] = float(g['c'].values[i])
        recs.append(r)
    t = pd.DataFrame(recs).sort_values(['sym', 'date'])
    t['prev'] = t.groupby('sym')['close'].shift(1)
    t = t.dropna(subset=['prev'])
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 1e4
    for h, _ in HOLDS:
        t['r%d' % h] = (t['c%d' % h] / t['op'] - 1.0) * 1e4 - FEE_BP
    return t


def main():
    t = build()
    sel = t[t['gap'] <= -60.0]           # 现行闸门：低开 <= -0.6%
    days = sel['date'].nunique()
    print('闸门 -0.6%%：%d 笔，%d 日，日均 %.1f 笔\n' % (len(sel), days,
                                                len(sel) / float(days)))
    print('%-8s %8s %8s %8s %8s %8s %8s' %
          ('卖点', '日均单笔', '按日t', '日胜率', '最差日', '标准差', '累计(6成仓)'))
    for h, nm in HOLDS:
        g = sel.groupby('date')['r%d' % h].mean()      # 每天等权一篮子
        v = g.values
        mu = v.mean()
        tt = mu / (v.std(ddof=1) / np.sqrt(len(v)))
        cum = v.sum() * 0.9 / 100.0        # 90% 敞口下的累计（%）
        print('%-8s %+8.1fbp %+8.2f %7.1f%% %+8.1fbp %7.1f %+8.2f%%' %
              (nm, mu, tt, (v > 0).mean() * 100, v.min(), v.std(ddof=1), cum))

    print('\n=== 09:31 卖一半 + 10:30 卖一半（分批）===')
    h = sel['r931'] * 0.5 + sel['r1030'] * 0.5
    sel = sel.assign(rhalf=h)
    g = sel.groupby('date')['rhalf'].mean()
    v = g.values
    print('日均单笔 %+.1fbp  按日 t=%+.2f  日胜率 %.1f%%  最差日 %+.1fbp  累计 %+.2f%%'
          % (v.mean(), v.mean() / (v.std(ddof=1) / np.sqrt(len(v))),
             (v > 0).mean() * 100, v.min(), v.sum() * 0.9 / 100.0))

    print('\n=== 10:30 相对 09:31 的增量，逐月 ===')
    sel = sel.assign(d=sel['r1030'] - sel['r931'])
    sel['mon'] = pd.to_datetime(sel['date']).dt.to_period('M').astype(str)
    for m, sub in sel.groupby('mon'):
        g = sub.groupby('date')['d'].mean()
        v = g.values
        print('  %s  %2d 日  增量 %+7.1fbp  按日t %+5.2f  正的天数 %d/%d'
              % (m, len(v), v.mean(),
                 v.mean() / (v.std(ddof=1) / np.sqrt(len(v))) if len(v) > 1 else 0,
                 (v > 0).sum(), len(v)))

    print('\n=== 分档（按日 t）===')
    for lo, hi in ((-60, -80), (-80, -100), (-100, -150), (-150, -200), (-200, -1e9)):
        sub = t[(t['gap'] > lo) & (t['gap'] <= hi)]
        if len(sub) < 20:
            continue
        for h, nm in ((931, '09:31'), (1030, '10:30')):
            g = sub.groupby('date')['r%d' % h].mean().values
            if len(g) < 5:
                continue
            print('  低开 %d~%dbp  %4d 笔  %d 日  卖%s  %+7.1fbp  t=%+5.2f'
                  % (-hi, -lo, len(sub), len(g), nm, g.mean(),
                     g.mean() / (g.std(ddof=1) / np.sqrt(len(g)))))


if __name__ == '__main__':
    main()