# coding=utf-8
"""Q 段稳健性检验：排名倾斜到底是真实结构还是挑出来的点

三组检验：
  R1 倾斜向量本身换 5 个形状（陡/缓/线性/平方根/只用前三分位）
  R2 按 score 连续加权（与排名向量无关，纯信息驱动）
  R3 逐月看 Q1 vs 最优形状，确认不是靠某一个月撑起来的
"""
from __future__ import print_function

import numpy as np

from bt_gap_tilt import build, pick_daily, CAP
import bt_gap_tilt as B


def w_from_vec(vec, n):
    v = np.array(vec, dtype=float)[:n]
    if len(v) < n:
        v = np.concatenate([v, np.full(n - len(v), v[-1])])
    return v / v.sum() * CAP


def evaluate(t, picks, fn, label, quiet=False):
    rows, worst = [], 0.0
    for day, sub in picks.items():
        if not len(sub):
            rows.append(0.0)
            continue
        w = fn(sub)
        r = float((sub['net'].values * w).sum()) / 100.0
        rows.append(r)
        worst = min(worst, r)
    v = np.array(rows)
    mu, sd = v.mean(), v.std(ddof=1)
    t_ = mu / (sd / np.sqrt(len(v)))
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    if not quiet:
        print('%-32s 日均 %+.4f%%  年化 %+6.1f%%  t %+5.2f  胜率 %4.1f%%  回撤 %5.2f%%  最差日 %+5.2f%%'
              % (label, mu, mu * 244, t_, (v > 0).mean() * 100, dd, worst))
    return v


def main():
    t = build()
    picks = pick_daily(t, 6)
    n_used = sum(1 for s in picks.values() if len(s))

    print('=== R1 倾斜形状敏感性（6 只时应为 90%%）===')
    base = evaluate(t, picks, lambda s: w_from_vec([1, 1, 1, 1, 1, 1], len(s)), '等权（现行）')
    shapes = [
        ([28, 22, 16, 12, 8, 4], '陡 28/22/16/12/8/4'),
        ([25, 20, 15, 12, 10, 8], '基准 25/20/15/12/10/8'),
        ([22, 19, 16, 14, 12, 7], '缓 22/19/16/14/12/7'),
        ([21, 19, 17, 15, 13, 5], '近等权 21/19/17/15/13/5'),
        ([30, 24, 18, 10, 5, 3], '极陡 30/24/18/10/5/3'),
        ([24, 21, 18, 14, 8, 5], '平方根型 24/21/18/14/8/5'),
    ]
    for vec, label in shapes:
        evaluate(t, picks, lambda s, v=vec: w_from_vec(v, len(s)), label)

    print('\n=== R2 按 score 连续加权（不预设形状）===')
    def w_score(s):
        sc = s['score'].values
        hi = sc.max() if len(sc) else 0
        r = np.clip(sc - sc.min() + 0.25 * max(hi, 1e-9), 1e-9, None) ** 1.0
        return r / r.sum() * CAP
    def w_score_sq(s):
        sc = s['score'].values
        r = np.clip(sc - sc.min() + 0.25 * max(sc.max(), 1e-9), 1e-9, None) ** 2.0
        return r / r.sum() * CAP
    evaluate(t, picks, w_score, 'score 线性加权')
    evaluate(t, picks, w_score_sq, 'score 平方加权')

    print('\n=== R3 逐月 Q1 vs 基准倾斜 ===')
    best = lambda s: w_from_vec([25, 20, 15, 12, 10, 8], len(s))
    d1 = evaluate(t, picks, lambda s: w_from_vec([1] * 6, len(s)), 'Q1', quiet=True)
    d2 = evaluate(t, picks, best, 'Q2', quiet=True)
    days = sorted(picks.keys())
    v1, v2 = dict(zip(days, d1)), dict(zip(days, d2))
    mm = {}
    for d in days:
        mm.setdefault(str(d)[:7], []).append((v1[d], v2[d]))
    print('%-10s %10s %10s %8s %6s' % ('月份', 'Q1日均', 'Q2日均', '差', 'Q2赢'))
    for k in sorted(mm):
        a = np.array(mm[k])
        win = (a[:, 1] > a[:, 0]).mean() * 100
        print('%-10s %+9.4f%% %+9.4f%% %+7.4f%% %5.0f%%'
              % (k, a[:, 0].mean(), a[:, 1].mean(), a[:, 1].mean() - a[:, 0].mean(), win))
    tot = np.array([[v1[d], v2[d]] for d in days])
    print('\n全期  Q1 %+.4f%%  Q2 %+.4f%%  提升 %+.1f%%  逐日 Q2 胜 %0.1f%%'
          % (tot[:, 0].mean(), tot[:, 1].mean(),
             (tot[:, 1].mean() / tot[:, 0].mean() - 1) * 100,
             (tot[:, 1] > tot[:, 0]).mean() * 100))
    print('实际选出 %d 只/日，%d 个有效日' % (6, n_used))


if __name__ == '__main__':
    main()