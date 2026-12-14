# coding=utf-8
"""Q7：选券规则 × 门槛 × 只数 的 2×2×2 正交检验

核心问题：生产在跑的是"纯低开深度"，研究结论是"复合分"。接上能赚多少？
必须在新门槛下也成立，否则就是在一个已经作废的配置上做文章。
"""
from __future__ import print_function

import numpy as np

from bt_gap_pool import build
import bt_gap_pool as Q


def daily(t, gap_hi, n_orders, method):
    out = {}
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= Q.GAP_LO * 100) & (g['gap'] <= gap_hi) &
              (g['amt20'] >= Q.AMT20_MIN) & (g['prev'] >= Q.P_MIN) & (g['prev'] <= Q.P_MAX) &
              (g['ret1'] >= Q.RET1_FLOOR * 100)]
        if not len(c):
            out[day] = 0.0
            continue
        if method == 'gap':
            sub = c.sort_values('gap').head(n_orders)
        else:
            sc = Q.W_GAP * Q.zs(-c['gap']) + Q.W_MOM * Q.zs(c['mom5']) + Q.W_AMT * Q.zs(c['amt20'])
            sub = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        out[day] = float((sub['net'].values * (Q.CAP / len(sub))).sum()) / 100.0
    return out


def stat(v):
    v = np.array(v)
    mu, sd = v.mean(), v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    return mu, mu * 244, mu / (sd / np.sqrt(len(v))), (v > 0).mean() * 100, dd


def main():
    t = build()
    days = sorted(t['date'].unique())
    print('%-14s %-8s %10s %9s %7s %7s %8s' %
          ('门槛', '只数', '日均', '年化', 't', '胜率', '回撤'))
    res = {}
    for gap_hi in [-0.4, -0.7]:
        for n in [5, 6]:
            for method in ['gap', 'score']:
                ser = daily(t, gap_hi, n, method)
                v = [ser[d] for d in days]
                mu, ann, tv, wr, dd = stat(v)
                res[(gap_hi, n, method)] = (v, mu)
                print('%-14s %-8d %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%%  %s'
                      % ('%.1f%%' % gap_hi, n, mu, ann, tv, wr, dd,
                         '纯深度(现行)' if method == 'gap' else '复合分'))
            a, b = res[(gap_hi, n, 'gap')][0], res[(gap_hi, n, 'score')][0]
            d = np.array(b) - np.array(a)
            print('%-14s %-8s %+9.4f%% 差异 t=%+.2f' %
                  ('', '接分增益', d.mean(), d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))))
        print()

    print('=== 关键对比：现行(纯深度,-0.4%,6只) vs 候选(复合分,-0.7%,5只) ===')
    cur = np.array(res[(-0.4, 6, 'gap')][0])
    new = np.array(res[(-0.7, 5, 'score')][0])
    d = new - cur
    print('现行 日均 %+.4f%%  候选 日均 %+.4f%%  提升 %+.1f%%  逐日赢 %.1f%%  t=%+.2f'
          % (cur.mean(), new.mean(), (new.mean() / cur.mean() - 1) * 100,
             (d > 0).mean() * 100, d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))))


if __name__ == '__main__':
    main()