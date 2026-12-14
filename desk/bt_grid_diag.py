# coding=utf-8
"""Z14b：网格每笔到底赚不赚——诊断 Z14 的负贡献

Z14 的合计比只做 A 段还低，说明网格在我的模拟里是净亏。三种可能：
  a) 入场条件写宽了（真实是"首次触价"，我的是"任何时刻低于阈值"）
  b) 成本给重了（我用 20bp 来回，网格自己的口径是约 6bp）
  c) 网格本来就不赚钱

这里只输出每笔毛收益的分布，把成本和仓位剥掉，直接看信号本身。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

from bt_grid_conflict import load, px_at, prep, GRID_X, GRID_GAP_FLOOR, GRID_START, GRID_END


def trades_first_touch(days):
    """首次触价口径：每只券每天只在第一次跌破阈值时接一手"""
    out = []
    for day in sorted(days):
        rows = days[day]
        allhm = sorted(set(h for r in rows for h in r['hh'] if GRID_START <= h <= GRID_END))
        done = set()
        for hm in allhm:
            if len(done) >= 3:
                break
            for r in rows:
                if r['sym'] in done:
                    continue
                if r['op'] <= r['prev'] * (1.0 + GRID_GAP_FLOOR):
                    continue
                px = px_at(r['hh'], r['c'], hm)
                if px <= 0 or px > r['prev'] * (1.0 - GRID_X):
                    continue
                done.add(r['sym'])
                px2 = px_at(r['hh'], r['c'], hm + 10)
                if px2 > 0:
                    out.append((px2 / px - 1.0) * 1e4)
    return np.array(out)


def trades_any(days):
    """任何时刻低于阈值都接（Z14 用的口径），每只券每天一次"""
    out = []
    for day in sorted(days):
        rows = days[day]
        allhm = sorted(set(h for r in rows for h in r['hh'] if GRID_START <= h <= GRID_END))
        done = set()
        for hm in allhm:
            for r in rows:
                if r['sym'] in done:
                    continue
                if r['op'] <= r['prev'] * (1.0 + GRID_GAP_FLOOR):
                    continue
                px = px_at(r['hh'], r['c'], hm)
                if px <= 0 or px > r['prev'] * (1.0 - GRID_X):
                    continue
                done.add(r['sym'])
                px2 = px_at(r['hh'], r['c'], hm + 10)
                if px2 > 0:
                    out.append((px2 / px - 1.0) * 1e4)
        if len(done) > 3:
            pass
    return np.array(out)


def rep(name, a):
    if not len(a):
        print('%s 无样本' % name)
        return
    print('%-14s 笔 %4d  均值 %+7.2fbp  中位 %+7.2fbp  胜率 %5.1f%%  t=%+6.2f'
          % (name, len(a), a.mean(), np.median(a), (a > 0).mean() * 100,
             a.mean() / (a.std(ddof=1) / np.sqrt(len(a)))))


def main():
    t = load()
    days = prep(t)
    print('券日 %d，%d 只，%d 日\n' % (len(t), t['sym'].nunique(), len(days)))
    rep('首次触价', trades_first_touch(days))
    rep('任意触价', trades_any(days))
    print('\n注：以上是毛收益（未扣费与滑点）。网格自己的口径是 1bp/边 + 2bp 滑点 ≈ 6bp 来回；')
    print('本仓库其他段落统一用 2bp 费 + 8bp 滑点 = 20bp 来回，偏保守。')


if __name__ == '__main__':
    main()