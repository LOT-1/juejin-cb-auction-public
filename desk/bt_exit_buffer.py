# coding=utf-8
"""Z10：上午收盘前的执行缓冲

11:30 是上午最后一根分钟线，实盘要在这个时刻把 90% 仓位卖完来不及。
这里量一下提前 5 / 10 / 15 分钟走的代价，以及 DONE_HM 的余量。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

import bt_exit_band as Z

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
TAGS = ['1030', '1100', '1115', '1120', '1125', '1130']


def build(tags):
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
        for tg in tags:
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
    for tg in tags:
        t['n' + tg] = (t['c' + tg] / t['op'] - 1.0) * 1e4 - 10.0
    return t


def daily(t, tg):
    col = 'n' + tg
    out = []
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= -6.0) & (g['gap'] <= -0.4) &
              (g['amt20'] >= 2e7) & (g['prev'] >= 90) & (g['prev'] <= 250) &
              (g['ret1'] >= -5.0)]
        if not len(c):
            out.append(0.0)
            continue
        sc = 0.4 * Z.zs(-c['gap']) + 0.4 * Z.zs(c['mom5']) + 0.2 * Z.zs(c['amt20'])
        sub = c.assign(score=sc).sort_values('score', ascending=False).head(5)
        w = min(Z.CAP / len(sub), Z.W_MAX)
        out.append((sub[col].values * w).sum() / 100.0)
    return np.array(out)


def main():
    t = build(TAGS)
    print('%-7s %10s %9s %7s %7s %8s %9s' %
          ('出场', '日均', '年化', 't', '胜率', '回撤', '最差日'))
    res = {}
    for tg in TAGS:
        v = daily(t, tg)
        res[tg] = v
        mu = v.mean()
        tv = mu / (v.std(ddof=1) / np.sqrt(len(v)))
        cum = np.cumprod(1 + v / 100.0)
        dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
        print('%-7s %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%% %+8.2f%%'
              % ('%s:%s' % (tg[:-2], tg[-2:]), mu, mu * 244, tv,
                 (v > 0).mean() * 100, dd, v.min()))

    print('\n相对 11:30 的代价（提前走的每一天少赚多少）：')
    for tg in TAGS[:-1]:
        d = res[tg] - res['1130']
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else 0
        print('  %s  差 %+.4f%%  t=%+.2f' % ('%s:%s' % (tg[:-2], tg[-2:]), d.mean(), tv))

    print('\n半半（10:00 卖一半、11:25 卖一半）：')
    for tg in ('1115', '1120', '1125', '1130'):
        v = 0.5 * res['1000'] + 0.5 * res[tg]
        mu = v.mean()
        tv = mu / (v.std(ddof=1) / np.sqrt(len(v)))
        cum = np.cumprod(1 + v / 100.0)
        dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
        print('  10:00+%s:%s  %+.4f%%/日  年化 %+.1f%%  t=%+.2f  回撤 %.2f%%  最差 %+.2f%%'
              % (tg[:-2], tg[-2:], mu, mu * 244, tv, dd, v.min()))


if __name__ == '__main__':
    main()