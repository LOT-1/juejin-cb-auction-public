# coding=utf-8
"""Q3：排名位置到底有没有边际差异——倾斜是否成立的唯一判据

如果第 1 名与第 6 名的单笔净收益没有单调差异，那倾斜就是纯粹的运气放大器，必须否决。
同时分月看，避免某一个月撑起全部差异。
"""
from __future__ import print_function

import numpy as np

from bt_gap_tilt import build, pick_daily


def main():
    t = build()
    picks = pick_daily(t, 6)
    rows = []
    for day, sub in picks.items():
        if not len(sub):
            continue
        for k, (_, r) in enumerate(sub.iterrows()):
            rows.append({'rank': k + 1, 'net': float(r['net']),
                         'gap': float(r['gap']), 'mom5': float(r['mom5']),
                         'score': float(r['score']), 'month': str(day)[:7]})
    d = __import__('pandas').DataFrame(rows)
    print('样本 %d 笔\n' % len(d))
    print('%-6s %8s %10s %10s %8s %10s' % ('名次', '笔数', '单笔均值', '中位数', '胜率', '平均低开'))
    for k in range(1, 7):
        s = d[d['rank'] == k]
        print('%-6d %8d %+9.2fbp %+9.2fbp %7.1f%% %+9.2f%%'
              % (k, len(s), s['net'].mean(), s['net'].median(),
                 (s['net'] > 0).mean() * 100, s['gap'].mean()))
    print()
    # 单调性检验：rank 与 net 的 Spearman
    from scipy.stats import spearmanr
    rho, p = spearmanr(d['rank'], d['net'])
    print('rank↔net  Spearman rho=%+.4f  p=%.4f' % (rho, p))
    rho2, p2 = spearmanr(d['score'], d['net'])
    print('score↔net Spearman rho=%+.4f  p=%.4f' % (rho2, p2))

    print('\n=== 第1名 vs 第6名 逐月差 ===')
    piv = d.pivot_table(index='month', columns='rank', values='net', aggfunc='mean')
    print('%-9s %9s %9s %9s' % ('月份', '第1名', '第6名', '差'))
    for m in piv.index:
        print('%-9s %+9.2fbp %+9.2fbp %+9.2fbp'
              % (m, piv.loc[m, 1], piv.loc[m, 6], piv.loc[m, 1] - piv.loc[m, 6]))

    # 单笔收益对组合的真实贡献：按排名加权才是有意义的
    print('\n=== 每名对组合日收益的贡献（90% 敞口）===')
    for k in range(1, 7):
        s = d[d['rank'] == k]
        print('第%d名  权重 15%%  日均贡献 %+.4f%%  /  倾斜后 %+.4f%%'
              % (k, s['net'].mean() * 0.15 / 100,
                 s['net'].mean() * [0.25, 0.20, 0.15, 0.12, 0.10, 0.08][k - 1] / 100))


if __name__ == '__main__':
    main()