# coding=utf-8
"""Z12：上午漂移是 alpha 还是 beta？

Z8-Z10 显示：低开承接后一直拿到 11:25 比 09:31 卖多赚 0.665%/日。
但如果**整个转债池**上午都在涨，那我们赚的是 beta，市场一跌就反过来。
这里把全池（同价格/流动性口径）当作基准，逐时点看"超额"是否随时间增长。

判据：
  - 超额随时间增长 → alpha，持多久吃多少
  - 超额平坦、基准上涨 → beta，必须停手
"""
from __future__ import print_function

import numpy as np
import pandas as pd

import bt_exit_band as Z

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
TAGS = ['931', '945', '1000', '1030', '1100', '1125']


def build():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        if len(hh) < 40:
            continue
        rec = {'sym': sym, 'date': day, 'op': float(g['o'].values[0]),
               'close': float(g['c'].values[-1]), 'amt': float(g['amt'].sum())}
        for tg in TAGS:
            i = max(0, np.searchsorted(hh, int(tg)) - 1)
            rec['c' + tg] = float(g['c'].values[i])
        recs.append(rec)
    t = pd.DataFrame(recs).sort_values(['sym', 'date']).reset_index(drop=True)
    g = t.groupby('sym')
    t['prev'] = g['close'].shift(1)
    t['ret1'] = g['close'].pct_change() * 100.0
    t['mom5'] = g['close'].pct_change(5) * 100.0
    t['amt20'] = g['amt'].transform(lambda s: s.rolling(20, min_periods=10).mean())
    t = t.dropna(subset=['prev', 'mom5', 'amt20']).copy()
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 100.0
    for tg in TAGS:
        t['r' + tg] = (t['c' + tg] / t['op'] - 1.0) * 100.0      # 相对开盘，百分数，未扣费
    return t


def main():
    t = build()
    days = sorted(t['date'].unique())
    print('%d 日，%d 只\n' % (len(days), t['sym'].nunique()))

    # 全池基准：每天满足价格/流动性口径的所有券，等权
    uni = t[(t['amt20'] >= 2e7) & (t['prev'] >= 90) & (t['prev'] <= 250)]

    print('【基准：全池等权，开盘→各时点】（%d 券日）' % len(uni))
    u = {}
    for tg in TAGS:
        u[tg] = uni.groupby('date')['r' + tg].mean()
        print('  %-6s %+7.3f%%' % ('%s:%s' % (tg[:-2], tg[-2:]), u[tg].mean()))

    print('\n【低开承接篮子：开盘→各时点】')
    sel = []
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= -6.0) & (g['gap'] <= -0.4) &
              (g['amt20'] >= 2e7) & (g['prev'] >= 90) & (g['prev'] <= 250) &
              (g['ret1'] >= -5.0)]
        if not len(c):
            continue
        sc = 0.4 * Z.zs(-c['gap']) + 0.4 * Z.zs(c['mom5']) + 0.2 * Z.zs(c['amt20'])
        sub = c.assign(score=sc).sort_values('score', ascending=False).head(5)
        row = {'date': day}
        for tg in TAGS:
            row['b' + tg] = sub['r' + tg].mean()
        sel.append(row)
    b = pd.DataFrame(sel).set_index('date')
    for tg in TAGS:
        print('  %-6s %+7.3f%%' % ('%s:%s' % (tg[:-2], tg[-2:]), b['b' + tg].mean()))

    print('\n【超额 = 篮子 - 基准】这才是能不能拿久的依据')
    print('%-7s %10s %10s %10s %8s' % ('时点', '篮子', '基准', '超额', 't'))
    ex = {}
    for tg in TAGS:
        d = (b['b' + tg] - u[tg].reindex(b.index)).dropna()
        ex[tg] = d
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('%-7s %+9.3f%% %+9.3f%% %+9.3f%% %+8.2f'
              % ('%s:%s' % (tg[:-2], tg[-2:]), b['b' + tg].mean(),
                 u[tg].reindex(b.index).mean(), d.mean(), tv))

    print('\n【超额随时间的增量】（正=拿更久确实多赚 alpha）')
    for a, c in zip(TAGS[:-1], TAGS[1:]):
        d = ex[c] - ex[a]
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('  %s->%s  超额增量 %+.4f%%  t=%+.2f  %s'
              % ('%s:%s' % (a[:-2], a[-2:]), '%s:%s' % (c[:-2], c[-2:]),
                 d.mean(), tv, '真 alpha' if (d.mean() > 0 and tv > 1.5) else
                 ('正向但不显著' if d.mean() > 0 else '没有 alpha')))

    print('\n【大盘方向对超额的影响】')
    df = pd.DataFrame({'date': list(b.index),
                       'bench': [u['1125'].get(d, np.nan) for d in b.index],
                       'ex': ex['1125'].values})
    df = df.dropna()
    up = df[df['bench'] > 0]
    dn = df[df['bench'] <= 0]
    print('  基准上涨 %d 日：超额 %+.3f%%' % (len(up), up['ex'].mean()))
    print('  基准下跌 %d 日：超额 %+.3f%%' % (len(dn), dn['ex'].mean()))
    if len(dn) > 3:
        tv = dn['ex'].mean() / (dn['ex'].std(ddof=1) / np.sqrt(len(dn)))
        print('  下跌日超额 t=%+.2f  %s' % (tv, '仍是正的' if dn['ex'].mean() > 0 else '翻负'))


if __name__ == '__main__':
    main()