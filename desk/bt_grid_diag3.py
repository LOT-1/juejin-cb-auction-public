# coding=utf-8
"""Z14d：阈值扫描——+62.2bp 到底属于哪个配置

文档说 GRID_X 5.5%→6.5% 时"剔除 A 段重叠后 沪 +62.2bp(t=2.23)/深 +73.1bp(t=2.30)"。
我按 6.5% 复现只有 +1~3bp。这里把阈值和持有期一起扫，看有没有一格能到 +60bp。
若全扫不出来，说明那个数不是这个规则下的数（口径已变或样本已变），不能再被引用。
"""
from __future__ import print_function

import numpy as np

from bt_grid_conflict import load, px_at, prep, GRID_GAP_FLOOR, GRID_START, GRID_END


def run(days, thr_x, hold, cross_only=True, maxn=3):
    out = []
    for day in sorted(days):
        rows = days[day]
        allhm = sorted(set(h for r in rows for h in r['hh'] if GRID_START <= h <= GRID_END))
        done = set()
        for hm in allhm:
            if len(done) >= maxn:
                break
            for r in rows:
                if r['sym'] in done:
                    continue
                if r['op'] <= r['prev'] * (1.0 + GRID_GAP_FLOOR):
                    continue
                px = px_at(r['hh'], r['c'], hm)
                if px <= 0:
                    continue
                thr = r['prev'] * (1.0 - thr_x)
                if px > thr:
                    continue
                if cross_only:
                    p0 = px_at(r['hh'], r['c'], hm - 1)
                    if p0 <= 0 or p0 <= thr:
                        continue
                done.add(r['sym'])
                px2 = px_at(r['hh'], r['c'], hm + hold) if hold else px_at(r['hh'], r['c'], 1455)
                if px2 > 0:
                    out.append((px2 / px - 1.0) * 1e4)
    return np.array(out)


def main():
    t = load()
    days = prep(t)
    print('券日 %d，%d 只，%d 日\n' % (len(t), t['sym'].nunique(), len(days)))
    print('%-8s %-8s %6s %10s %8s %7s' % ('阈值', '持有', '笔数', '毛均值bp', 't', '胜率'))
    for x in (0.03, 0.045, 0.055, 0.065, 0.08, 0.10):
        for hold, hl in ((10, '10分'), (30, '30分'), (None, '收盘')):
            a = run(days, x, hold)
            if len(a) < 5:
                continue
            tv = a.mean() / (a.std(ddof=1) / np.sqrt(len(a)))
            print('%-8s %-8s %6d %+10.2f %+8.2f %6.1f%%'
                  % ('%.1f%%' % (x * 100), hl, len(a), a.mean(), tv, (a > 0).mean() * 100))
        print('')


if __name__ == '__main__':
    main()