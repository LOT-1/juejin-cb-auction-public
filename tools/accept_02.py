# coding=utf-8
"""02 转债盘的验收闸（预先注册，不许事后改口径）。

为什么要有这个
--------------
可转债这条线已经反复出现"用 5 天样本调参、下一轮被推翻"的情况：
09:24:50 vs 09:24:58、N=10 vs N=6、限价 0.996 vs 1.000 vs 1.007，
每一轮都能在短样本上找到"更好"的参数，但换一套样本就反转。

所以把判据提前写死在这里，等 auction_snap 攒够天数后自动出结论。
参数一律不许在看到结果后再改。

判据（三条全过才算通过）
----------------------
A. 主判据：09:24:52 估算口径、门槛 -0.4%、填满 6 只、成本 1bp 的日收益均值 > 0
B. 尾部独立性：剔除表现最好的 1 个交易日后，剩余日均值仍 > 0
C. 中位数：单笔收益中位数 > 0（避免全部利润来自 1-2 笔极端值）

另附费率敏感性：把成本换成深市 1‰ 单边（往返 20bp）后重算 A。
若 A 过、费率下不过，结论记为"仅在万 0.5 及以下成立"。

样本门槛
--------
至少 15 个有效交易日。少于 15 天只输出描述统计，不出结论。

用法
----
    python accept_02.py
    python accept_02.py --min-days 20
"""
from __future__ import print_function

import glob
import io
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR = os.environ.get('AUCTION_SNAP_DIR') or os.path.join(HERE, 'research', 'auction_snap')

EST_HM = '09:24:52'
AUC_HM = '09:25:00'
EXIT_HM = '09:31:00'
GAP_THR = -0.004
ORDERS = 6
EXPOSURE = 0.90
COST = 0.0001          # 万1，账户已生效档
COST_DEEP = 0.0020     # 深市可转债默认 1‰ 单边 = 往返 20bp
MIN_DAYS = 15


def _hm(text):
    """'09:24:52' 或 '2026-12-14 09:24:52' -> 当日秒数。"""
    s = str(text).strip()
    if ' ' in s:
        s = s.split(' ')[-1]
    p = s.split(':')
    return int(p[0]) * 3600 + int(p[1]) * 60 + int(p[2])


def load_day(path):
    df = pd.read_csv(path)
    need = {'code', 'time', 'prev_close', 'price', 'bid1', 'ask1'}
    if not need.issubset(set(df.columns)):
        return None
    df['sec'] = df['time'].map(lambda x: _hm(x) if isinstance(x, str) and ':' in x else np.nan)
    df = df.dropna(subset=['sec', 'prev_close'])
    df = df[df['prev_close'] > 0]
    out = []
    for code, g in df.groupby('code'):
        g = g.sort_values('sec')
        pre = g[(g['sec'] <= _hm(EST_HM)) & (g['bid1'] > 0)]
        if pre.empty:
            continue
        est = float(pre.iloc[-1]['bid1'])
        auc = g[g['sec'] >= _hm(AUC_HM)]
        auc = auc[auc['price'] > 0]
        if auc.empty:
            continue
        final = float(auc.iloc[0]['price'])
        ex = g[(g['sec'] >= _hm(EXIT_HM)) & (g['price'] > 0)]
        if ex.empty:
            continue
        out.append((code, est, final, float(ex.iloc[0]['price']), float(g.iloc[-1]['prev_close'])))
    if not out:
        return None
    d = pd.DataFrame(out, columns=['code', 'est', 'final', 'exit', 'prev_close'])
    d['gap_est'] = d['est'] / d['prev_close'] - 1.0
    d['filled'] = d['final'] <= d['prev_close']
    d['ret'] = d['exit'] / d['final'] - 1.0
    d['day'] = os.path.basename(path).replace('.csv', '')
    return d


def build():
    files = sorted(glob.glob(os.path.join(SNAP_DIR, '*.csv')))
    frames = []
    bad = []
    for fp in files:
        try:
            d = load_day(fp)
        except Exception as exc:
            bad.append((os.path.basename(fp), str(exc)))
            continue
        if d is None or len(d) == 0:
            bad.append((os.path.basename(fp), '无可解析行'))
            continue
        frames.append(d)
    if not frames:
        return None, len(files), bad
    return pd.concat(frames, ignore_index=True), len(files), bad


def daily(allx, cost):
    rows = []
    for day, g in allx.groupby('day'):
        c = g[g['gap_est'] <= GAP_THR]
        c = c[c['filled']].sort_values('gap_est').head(ORDERS)
        if len(c) == 0:
            rows.append((day, 0, 0.0))
            continue
        r = c['ret'] - cost
        rows.append((day, len(c), float(r.sum()) * EXPOSURE / ORDERS))
    return pd.DataFrame(rows, columns=['day', 'n', 'port'])


def report(allx, cost, label):
    dd = daily(allx, cost)
    mu = dd['port'].mean() * 10000
    sd = dd['port'].std(ddof=1) * 10000
    tt = mu / sd * np.sqrt(len(dd)) if sd > 0 else float('nan')
    eq = (1 + dd['port']).cumprod()
    mdd = float((eq / eq.cummax() - 1).min())
    print('  %-22s 天数%3d  日%+8.2fbp  t=%+5.2f  累计%.4f  回撤%+6.2f%%'
          % (label, len(dd), mu, tt, eq.iloc[-1], mdd * 100))
    return dd, mu, tt


def main():
    min_days = MIN_DAYS
    args = sys.argv[1:]
    if '--min-days' in args:
        min_days = int(args[args.index('--min-days') + 1])

    if not os.path.isdir(SNAP_DIR):
        print('采集目录不存在：%s' % SNAP_DIR)
        print('结论：样本 0 天，无法评估。')
        return 3

    allx, nfile, bad = build()
    if allx is None:
        print('采集文件 %d 个，可用 0 个。' % nfile)
        for name, why in bad[:5]:
            print('  跳过 %s：%s' % (name, why))
        print('\n结论：样本 0 天，无法评估。继续积累。')
        return 3

    ndays = allx['day'].nunique()
    print('=' * 68)
    print('02 验收闸（预先注册口径，禁止事后改参）')
    print('=' * 68)
    print('采集目录：%s' % SNAP_DIR)
    print('文件 %d 个，可用交易日 %d 天，券日样本 %d 条' % (nfile, ndays, len(allx)))
    for name, why in bad[:5]:
        print('  跳过 %s：%s' % (name, why))
    print()

    print('描述统计：')
    dd1, mu1, t1 = report(allx, COST, '万1 成本')
    dd2, mu2, t2 = report(allx, COST_DEEP, '深市1‰(往返20bp)')

    trades = []
    for day, g in allx.groupby('day'):
        c = g[g['gap_est'] <= GAP_THR]
        c = c[c['filled']].sort_values('gap_est').head(ORDERS)
        trades.extend(list(c['ret'] - COST))
    trades = pd.Series(trades, dtype=float)

    print()
    print('逐笔：n=%d  均值%+.2fbp  中位%+.2fbp  胜率%.1f%%'
          % (len(trades), trades.mean() * 10000, trades.median() * 10000,
             (trades > 0).mean() * 100))

    if ndays < min_days:
        print()
        print('结论：仅 %d 个交易日，少于门槛 %d 天，不出结论，继续积累。' % (ndays, min_days))
        return 3

    # A 主判据
    a = mu1 > 0
    # B 尾部独立性：剔除最好的一天；剩余不足 5 天则无法判断
    best = dd1['port'].idxmax()
    rest = dd1.drop(best)
    if len(rest) >= 5:
        mu_b = rest['port'].mean() * 10000
        b = mu_b > 0
    else:
        mu_b = float('nan')
        b = None
    # C 中位数
    c_mid = trades.median() > 0

    print()
    print('=' * 68)
    print('判定')
    print('=' * 68)
    print('  A 主判据  日收益均值 %+8.2fbp > 0              %s' % (mu1, '通过' if a else '不通过'))
    if b is None:
        print('  B 尾部独立 剔除最优日(%.2fbp)后剩余 %d 天，不足 5 天   样本不足'
              % (dd1['port'].max() * 10000, len(rest)))
    else:
        print('  B 尾部独立 剔除最优日(%.2fbp)后 %+8.2fbp > 0   %s'
              % (dd1['port'].max() * 10000, mu_b, '通过' if b else '不通过'))
    print('  C 中位数  单笔中位 %+8.2fbp > 0                %s'
          % (trades.median() * 10000, '通过' if c_mid else '不通过'))
    print('  费率敏感性 深市1‰(往返20bp) 日收益 %+8.2fbp > 0   %s'
          % (mu2, '通过' if mu2 > 0 else '不通过'))

    print()
    if b is None:
        print('结论：样本不足以做尾部独立性检验（剔除最优日后剩余 %d 天），不出结论。' % len(rest))
        return 3
    if a and b and c_mid:
        if mu2 > 0:
            print('结论：通过。信号在扣掉深市 1‰ 后仍为正，可以维持 02 生产。')
        else:
            print('结论：条件通过。仅在费率谈到万0.5 及以下时成立；若维持深市 1‰，应停用 02。')
        return 0
    print('结论：不通过。该信号在真实执行口径下不成立，02 应停用，不再调参。')
    return 1


if __name__ == '__main__':
    sys.exit(main())
