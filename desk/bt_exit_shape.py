# coding=utf-8
"""Z9：出场梯子的形状稳不稳

Z8 显示日均一路涨到 11:30（+1.18%），10:30 之后每一步都不显著。
这里只问一件事：形状在前后半段是否一致？
  - 若前半段在 11:30 见顶、后半段在 10:00 见顶 → 形状是噪声，只能取最早那个显著点（10:00）
  - 若两段都在 10:00-10:30 附近进入平台 → 平台是真的，可以取平台上沿
另外给出口袋里的"半半"方案作对照：一半早卖、一半晚卖，降单点风险。
"""
from __future__ import print_function

import numpy as np

import bt_exit_ladder as L
import bt_exit_band as Z

TAGS = ['931', '945', '1000', '1015', '1030', '1100', '1130']


def daily_all(t):
    return dict((tag, L.daily(t, tag)) for tag in TAGS)


def seg(v, sl):
    return v[sl]


def show(name, v, n):
    mu = v.mean()
    tv = mu / (v.std(ddof=1) / np.sqrt(len(v)))
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    print('  %-10s %+8.4f%%  t=%+6.2f  胜%5.1f%%  回撤 %6.2f%%'
          % (name, mu, tv, (v > 0).mean() * 100, dd))


def main():
    t = L.build_multi()
    d = daily_all(t)
    n = len(d['931'])
    h = n // 2
    print('共 %d 日，前后各 %d 日\n' % (n, h))

    halves = [('前半', slice(0, h)), ('后半', slice(h, None))]
    tab = {}
    for lab, sl in halves:
        print('【%s】' % lab)
        for tag in TAGS:
            v = seg(d[tag], sl)
            mu = v.mean()
            tv = mu / (v.std(ddof=1) / np.sqrt(len(v)))
            tab[(lab, tag)] = (mu, tv)
            print('  %-7s %+8.4f%%  t=%+6.2f' % ('%s:%s' % (tag[:-2], tag[-2:]), mu, tv))
        print()

    print('【形状对照】两段各自的最优时点：')
    for lab, _ in halves:
        best = max(TAGS, key=lambda tg: tab[(lab, tg)][0])
        print('  %s 最优 %s:%s（%+.4f%%）'
              % (lab, best[:-2], best[-2:], tab[(lab, best)][0]))

    print('\n【边际增幅在两段里是否同号】（正=两段都还在涨）')
    for a, b in zip(TAGS[:-1], TAGS[1:]):
        r1 = tab[('前半', b)][0] - tab[('前半', a)][0]
        r2 = tab[('后半', b)][0] - tab[('后半', a)][0]
        print('  %s->%s  前半 %+.4f%%  后半 %+.4f%%  %s'
              % ('%s:%s' % (a[:-2], a[-2:]), '%s:%s' % (b[:-2], b[-2:]),
                 r1, r2, '同号' if r1 * r2 > 0 else '异号★'))

    print('\n【半半方案】（各 45% 仓位，两个时点各卖一半）')
    base = d['931']
    for a, b in (('931', '1000'), ('1000', '1030'), ('1000', '1130'),
                 ('945', '1030'), ('1000', '1457')):
        v = 0.5 * d[a] + 0.5 * d[b]
        show('%s+%s' % ('%s:%s' % (a[:-2], a[-2:]), '%s:%s' % (b[:-2], b[-2:])), v, n)
        dd = v - base
        tv = dd.mean() / (dd.std(ddof=1) / np.sqrt(len(dd)))
        print('            相对 09:31 增量 %+.4f%%  t=%+.2f' % (dd.mean(), tv))

    print('\n【单点方案的对照】')
    for tag in ('931', '1000', '1030', '1130'):
        show('%s:%s' % (tag[:-2], tag[-2:]), d[tag], n)


if __name__ == '__main__':
    main()