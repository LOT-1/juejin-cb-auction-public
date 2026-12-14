# coding=utf-8
"""Q9：仓位模型的最终扫描（决定 v20.1 怎么改）

线上 _sized_weights 只在总量超 90% 时缩仓、从不补仓：
  n=1 → 35%（闲置 55%）  n=2 → 70%（闲置 20%）  n=3 → 90%  n>=4 → 90%
而 109 日实测 1-2 只候选日的单笔净收益是全样本最高的一档（+0.662%，t=3.49），
闲置恰恰发生在最该上的日子。

本脚本同时扫：MAX_ORDERS（核心只数）、MAX_W_SINGLE（单票上限）、选券规则。
"""
from __future__ import print_function

import numpy as np

from bt_gap_pool import build
import bt_gap_pool as Q

W_SAT = 0.02


def make_w(n, max_orders, w_max):
    if n <= 0:
        return []
    n_core = min(n, max_orders)
    ws = [w_max] * n_core + [W_SAT] * (n - n_core)
    tot = sum(ws)
    if tot > Q.CAP:
        k = Q.CAP / tot * (1.0 - 1e-9)
        ws = [w * k for w in ws]
    return np.array(ws)


def daily(t, gap_hi, n_orders, method, max_orders, w_max):
    out, counts = {}, []
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= Q.GAP_LO * 100) & (g['gap'] <= gap_hi) &
              (g['amt20'] >= Q.AMT20_MIN) & (g['prev'] >= Q.P_MIN) & (g['prev'] <= Q.P_MAX) &
              (g['ret1'] >= Q.RET1_FLOOR * 100)]
        if not len(c):
            out[day] = 0.0
            counts.append(0)
            continue
        if method == 'gap':
            sub = c.sort_values('gap').head(n_orders)
        else:
            sc = Q.W_GAP * Q.zs(-c['gap']) + Q.W_MOM * Q.zs(c['mom5']) + Q.W_AMT * Q.zs(c['amt20'])
            sub = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        w = make_w(len(sub), max_orders, w_max)
        counts.append(len(sub))
        out[day] = float((sub['net'].values * w).sum()) / 100.0
    return out, np.array(counts)


def stat(v):
    v = np.array(v)
    mu, sd = v.mean(), v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    return mu, mu * 244, mu / (sd / np.sqrt(len(v))), (v > 0).mean() * 100, dd


def main():
    t = build()
    days = sorted(t['date'].unique())
    print('%-38s %10s %9s %7s %7s %8s %10s' %
          ('配置', '日均', '年化', 't', '胜率', '回撤', '实际敞口'))
    res = {}
    for mo, wm in [(4, 0.35), (4, 0.45), (5, 0.35), (5, 0.45), (6, 0.35)]:
        for method in ['gap', 'score']:
            ser, cnt = daily(t, -0.4, 6, method, mo, wm)
            v = [ser[d] for d in days]
            mu, ann, tv, wr, dd = stat(v)
            exp_ = np.mean([sum(make_w(c, mo, wm)) for c in cnt if c > 0])
            lab = 'MAX_ORDERS=%d 上限%.0f%% %s' % (mo, wm * 100, '纯深度' if method == 'gap' else '复合分')
            res[(mo, wm, method)] = v
            print('%-38s %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%% %9.1f%%'
                  % (lab, mu, ann, tv, wr, dd, exp_ * 100))
        print()

    print('候选只数分布：', dict((int(k), int(v)) for k, v in
                            zip(*np.unique(np.array([int(x) for x in
                                                     daily(t, -0.4, 6, 'score', 4, 0.35)[1]]),
                                           return_counts=True))))
    cur = np.array(res[(4, 0.35, 'gap')])
    print('\n%-34s %10s %8s %7s %7s %8s' % ('相对生产（4/35%/纯深度）', '日均', '提升', '逐日赢', 't', ''))
    for k, v in res.items():
        if k == (4, 0.35, 'gap'):
            continue
        v = np.array(v)
        d = v - cur
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('%-34s %+9.4f%% %+7.1f%% %6.1f%% %+7.2f'
              % ('MAX_ORDERS=%d 上限%.0f%% %s' % (k[0], k[1] * 100, '纯深度' if k[2] == 'gap' else '复合分'),
                 v.mean(), (v.mean() / cur.mean() - 1) * 100, (d > 0).mean() * 100, tv))


if __name__ == '__main__':
    main()