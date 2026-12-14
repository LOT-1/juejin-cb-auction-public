# coding=utf-8
"""Z14c：网格口径的三处歧义，到底哪一个能复现 +62bp

1. 「跌破」定义：a) 当前价低于阈值（代码实现） b) 前一分钟还在阈值上方、这一分钟跌破
2. 出场：10 分钟 vs 持到收盘
3. 触价时点越晚越差？分上午/下午

如果 b 能复现 +60bp 而 a 不能，说明代码实现的规则和研究口径不是一回事——
这和第 v20.1/v20.2 那两个死代码是同一类问题。
"""
from __future__ import print_function

import numpy as np

from bt_grid_conflict import load, px_at, prep, GRID_X, GRID_GAP_FLOOR, GRID_START, GRID_END


def collect(days, cross_only, hold, tmin=935, tmax=1440):
    out = []
    for day in sorted(days):
        rows = days[day]
        # 生成时间轴（只用真实出现过的分钟，避免午休跳跃）
        allhm = sorted(set(h for r in rows for h in r['hh'] if GRID_START <= h <= GRID_END))
        done = set()
        for hm in allhm:
            if hm < tmin or hm > tmax:
                continue
            if len(done) >= 3:
                break
            for r in rows:
                if r['sym'] in done:
                    continue
                if r['op'] <= r['prev'] * (1.0 + GRID_GAP_FLOOR):
                    continue
                px = px_at(r['hh'], r['c'], hm)
                if px <= 0:
                    continue
                thr = r['prev'] * (1.0 - GRID_X)
                if px > thr:
                    continue
                if cross_only:
                    prev_px = px_at(r['hh'], r['c'], hm - 1)
                    if prev_px <= 0 or prev_px <= thr:
                        continue          # 上一分钟就已经在阈值下方，不算"跌破"
                done.add(r['sym'])
                if hold == 'close':
                    px2 = px_at(r['hh'], r['c'], 1455)
                else:
                    px2 = px_at(r['hh'], r['c'], hm + 10)
                if px2 > 0:
                    out.append((px2 / px - 1.0) * 1e4)
    return np.array(out)


def rep(name, a):
    if not len(a):
        print('%-26s 无样本' % name)
        return
    t = a.mean() / (a.std(ddof=1) / np.sqrt(len(a))) if len(a) > 2 else 0
    print('%-26s 笔 %4d  毛均值 %+8.2fbp  中位 %+7.2fbp  胜率 %5.1f%%  t=%+6.2f'
          % (name, len(a), a.mean(), np.median(a), (a > 0).mean() * 100, t))


def main():
    t = load()
    days = prep(t)
    print('券日 %d，%d 只，%d 日\n' % (len(t), t['sym'].nunique(), len(days)))
    rep('a 已低于阈值 / 持10分', collect(days, False, 10))
    rep('b 跌破瞬间 / 持10分', collect(days, True, 10))
    rep('a 已低于阈值 / 持到收盘', collect(days, False, 'close'))
    rep('b 跌破瞬间 / 持到收盘', collect(days, True, 'close'))
    print('\n时段拆解（b 口径、持 10 分）：')
    for lo, hi, lab in ((935, 1000, '09:35-10:00'), (1001, 1130, '10:01-11:30'),
                        (1301, 1440, '13:01-14:40')):
        rep('  ' + lab, collect(days, True, 10, lo, hi))


if __name__ == '__main__':
    main()