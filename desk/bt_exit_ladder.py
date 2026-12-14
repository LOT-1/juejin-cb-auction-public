# coding=utf-8
"""Z8：出场时点全梯子

Z7 发现 10:30 也显著（bootstrap 下界 +0.30%）。如果"拿越久越好"是单调的，
那 10:00 这个"竞价后半小时"的说法就是我编出来的故事，真实机制是
"低开后的均值回归会持续一段"，必须找到它在哪里停。

梯子：09:31 / 09:45 / 10:00 / 10:15 / 10:30 / 11:00 / 11:30 / 13:30 / 14:00 / 14:57
每档报：日均、年化、t、胜率、回撤、最差日、5% 条件风险、单位风险收益。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

import bt_exit_band as Z

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
LADDER = ['931', '945', '1000', '1015', '1030', '1100', '1130', '1330', '1400', '1457']


def build_multi():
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
        for tag in LADDER:
            i = max(0, np.searchsorted(hh, int(tag)) - 1)
            rec['c' + tag] = float(g['c'].values[i])
        recs.append(rec)
    t = pd.DataFrame(recs).sort_values(['sym', 'date']).reset_index(drop=True)
    g = t.groupby('sym')
    t['prev'] = g['close'].shift(1)
    t['ret1'] = g['close'].pct_change() * 100.0
    t['mom5'] = g['close'].pct_change(5) * 100.0
    t['amt20'] = g['amt'].transform(lambda s: s.rolling(20, min_periods=10).mean())
    t = t.dropna(subset=['prev', 'mom5', 'amt20']).copy()
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 100.0
    for tag in LADDER:
        t['n' + tag] = (t['c' + tag] / t['op'] - 1.0) * 1e4 - 2.0 - 8.0
    return t


def daily(t, tag):
    col = 'n' + tag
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


def rep(v):
    mu, sd = v.mean(), v.std(ddof=1)
    tv = mu / (sd / np.sqrt(len(v)))
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    cvar = v[v <= np.percentile(v, 5)].mean()
    return mu, mu * 244, tv, (v > 0).mean() * 100, dd, v.min() * 100, cvar, mu / sd * np.sqrt(244)


def main():
    t = build_multi()
    print('券日 %d，%d 只，%d 日\n' % (len(t), t['sym'].nunique(), t['date'].nunique()))
    print('%-7s %10s %9s %7s %7s %8s %8s %9s %7s' %
          ('出场', '日均', '年化', 't', '胜率', '回撤', '最差日', '5%CVaR', '夏普'))
    res = {}
    for tag in LADDER:
        v = daily(t, tag)
        res[tag] = v
        mu, ann, tv, wr, dd, worst, cvar, shp = rep(v)
        lab = '%s:%s' % (tag[:-2], tag[-2:])
        print('%-7s %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%% %+7.2f%% %+8.2f%% %7.2f'
              % (lab, mu, ann, tv, wr, dd, worst, cvar, shp))

    base = res['931']
    print('\n相对 09:31 的增量（日均 / t / 逐日赢面）：')
    for tag in LADDER[1:]:
        d = res[tag] - base
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('  %s  %+.4f%%  t=%+.2f  逐日赢 %.1f%%' %
              ('%s:%s' % (tag[:-2], tag[-2:]), d.mean(), tv, (d > 0).mean() * 100))

    print('\n边际（每一档相对前一档）：')
    for a, b in zip(LADDER[:-1], LADDER[1:]):
        d = res[b] - res[a]
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('  %s->%s  %+.4f%%  t=%+.2f  %s' %
              ('%s:%s' % (a[:-2], a[-2:]), '%s:%s' % (b[:-2], b[-2:]),
               d.mean(), tv, '还在涨' if d.mean() > 0 else '转头了'))


if __name__ == '__main__':
    main()