# coding=utf-8
"""Z5：出场时点的矛盾复核

Z4 给出 10:00 卖比 09:31 卖日均翻倍（+0.93% vs +0.51%，差异 t=3.80），
但 P3 的旧结论是 09:31 更优（10:00 的按日 t 只有 3.28）。两者必须有一方错。
本脚本逐层拆：单笔均值 → 逐月 → 去极值 → 分批出场。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

from bt_exit_band import build, zs

CAP, W_MAX = 0.90, 0.45


def picks_table(t, n_orders=5):
    rows = []
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= -6.0) & (g['gap'] <= -0.4) &
              (g['amt20'] >= 2e7) & (g['prev'] >= 90) & (g['prev'] <= 250) &
              (g['ret1'] >= -5.0)]
        if not len(c):
            continue
        sc = 0.4 * zs(-c['gap']) + 0.4 * zs(c['mom5']) + 0.2 * zs(c['amt20'])
        sub = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        for _, r in sub.iterrows():
            rows.append({'date': day, 'sym': r['sym'], 'gap': r['gap'],
                         'n931': r['n931'], 'n1000': r['n1000'], 'n1030': r['n1030']})
    return pd.DataFrame(rows)


def main():
    t = build()
    d = picks_table(t)
    print('成交样本 %d 笔、%d 日\n' % (len(d), d['date'].nunique()))

    print('=== 单笔净收益（已扣 2bp 费 + 8bp 滑点）===')
    print('%-10s %10s %10s %10s %10s' % ('出场', '均值', '中位', '胜率', '标准差'))
    for k in ('n931', 'n1000', 'n1030'):
        s = d[k]
        print('%-10s %+9.2fbp %+9.2fbp %9.1f%% %9.1f' %
              (k, s.mean(), s.median(), (s > 0).mean() * 100, s.std()))
    print('\n09:31→10:00 这段的增量：%+.2fbp（中位 %+.2fbp，为正比例 %.1f%%）'
          % ((d['n1000'] - d['n931']).mean(), (d['n1000'] - d['n931']).median(),
             ((d['n1000'] - d['n931']) > 0).mean() * 100))

    print('\n=== 逐月：09:31 与 10:00 的组合日收益 ===')
    days = sorted(d['date'].unique())
    per_day = {}
    for day, g in d.groupby('date'):
        w = min(CAP / len(g), W_MAX)
        per_day[day] = (float((g['n931'] * w).sum()) / 100.0,
                        float((g['n1000'] * w).sum()) / 100.0,
                        float((g['n1030'] * w).sum()) / 100.0,
                        float(((g['n931'] + g['n1000']) / 2 * w).sum()) / 100.0)
    mm = {}
    for day in days:
        mm.setdefault(str(day)[:7], []).append(day)
    print('%-9s %10s %10s %10s %10s' % ('月份', '09:31', '10:00', '10:30', '半半'))
    win = 0
    for m in sorted(mm):
        a = np.mean([per_day[x][0] for x in mm[m]])
        b = np.mean([per_day[x][1] for x in mm[m]])
        c = np.mean([per_day[x][2] for x in mm[m]])
        e = np.mean([per_day[x][3] for x in mm[m]])
        win += 1 if b > a else 0
        print('%-9s %+9.4f%% %+9.4f%% %+9.4f%% %+9.4f%%' % (m, a, b, c, e))
    print('逐月 10:00>09:31：%d/%d\n' % (win, len(mm)))

    print('=== 去极值：按日收益剔掉最好的 N%% 后 ===')
    for lab, idx in (('09:31', 0), ('10:00', 1), ('半半', 3)):
        v = np.array([per_day[x][idx] for x in days])
        for cut in (0, 3, 5, 10):
            vv = np.sort(v)[::-1]
            k = max(1, int(len(v) * cut / 100))
            keep = vv[k:]
            print('  %-6s 剔除最好 %2d%% 后 日均 %+.4f%%' % (lab, cut, keep.mean()), end='')
        print()
    print()

    print('=== 风险 ===')
    for lab, idx in (('09:31', 0), ('10:00', 1), ('10:30', 2), ('半半', 3)):
        v = np.array([per_day[x][idx] for x in days])
        print('  %-6s 最差日 %+.3f%%  日波动 %.3f%%  年化波动 %.1f%%'
              % (lab, v.min(), v.std(ddof=1), v.std(ddof=1) * np.sqrt(244)))


if __name__ == '__main__':
    main()