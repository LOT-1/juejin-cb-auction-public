# coding=utf-8
"""Z4：分层出场 + 下沿扫描（真实分仓公式、n=5、复合分选券）

!! 2026-12-18 口径警示（v21.0）：本文件 build() 的 ret1 / mom5 / amt20 是「当日」口径
   （close.pct_change()、rolling().mean() 都含当日收盘/全天成交额 → 未来函数，
   corr(ret1, 当日开盘→收盘涨幅)=0.94）。凡是用这三列做的选券打分、门槛、权重结论全部偏高、
   作废。无未来函数的构建器改用同目录 bt_clean.py（特征 shift(1)，并含 range_prev 过滤）；
   本文件只剩 gap / prev / 出场价差这些「开盘即知」的列还能用。

假设：P1 分档显示深度低开 10:00 卖更肥（+70.16 vs +44.73bp），浅档 10:00 更差。
      若两者能各自取所长——深档拿到 10:00、浅档 09:31 就走——组合级能否提升？
同时扫 GAP_LO（-4% / -6% / -8%），这一档从来没在组合级验过。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\quant_data\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0
SLIP_BP = 8.0
CAP, W_MAX = 0.90, 0.45


def build():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        if len(hh) < 40:
            continue
        i931 = max(0, np.searchsorted(hh, 931) - 1)
        i1000 = max(0, np.searchsorted(hh, 1000) - 1)
        i1030 = max(0, np.searchsorted(hh, 1030) - 1)
        recs.append({'sym': sym, 'date': day, 'op': float(g['o'].values[0]),
                     'c931': float(g['c'].values[i931]),
                     'c1000': float(g['c'].values[i1000]),
                     'c1030': float(g['c'].values[i1030]),
                     'close': float(g['c'].values[-1]),
                     'amt': float(g['amt'].sum())})
    t = pd.DataFrame(recs).sort_values(['sym', 'date']).reset_index(drop=True)
    g = t.groupby('sym')
    t['prev'] = g['close'].shift(1)
    t['ret1'] = g['close'].pct_change() * 100.0
    t['mom5'] = g['close'].pct_change(5) * 100.0
    t['amt20'] = g['amt'].transform(lambda s: s.rolling(20, min_periods=10).mean())
    t = t.dropna(subset=['prev', 'mom5', 'amt20']).copy()
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 100.0
    for k, col in (('n931', 'c931'), ('n1000', 'c1000'), ('n1030', 'c1030')):
        t[k] = (t[col] / t['op'] - 1.0) * 1e4 - FEE_BP - SLIP_BP
    return t


def zs(s):
    sd = s.std()
    return (s - s.mean()) / sd if sd and sd > 1e-12 else s * 0.0


def run(t, gap_lo, n_orders, scheme):
    """scheme: 'e931' | 'e1000' | 'band'（深档 10:00 / 浅档 09:31）"""
    daily = []
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= gap_lo) & (g['gap'] <= -0.4) &
              (g['amt20'] >= 2e7) & (g['prev'] >= 90) & (g['prev'] <= 250) &
              (g['ret1'] >= -5.0)]
        if not len(c):
            daily.append(0.0)
            continue
        sc = 0.4 * zs(-c['gap']) + 0.4 * zs(c['mom5']) + 0.2 * zs(c['amt20'])
        sub = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        w = min(CAP / len(sub), W_MAX)
        if scheme == 'e931':
            r = (sub['n931'].values * w).sum()
        elif scheme == 'e1000':
            r = (sub['n1000'].values * w).sum()
        elif scheme == 'band':          # 深于 -1.5% 拿 10:00，其余 09:31
            r = 0.0
            for _, row in sub.iterrows():
                v = row['n1000'] if row['gap'] <= -1.5 else row['n931']
                r += v * w
        elif scheme == 'band2':         # 深于 -2.0% 拿 10:30 其余 09:31
            r = 0.0
            for _, row in sub.iterrows():
                v = row['n1030'] if row['gap'] <= -2.0 else row['n931']
                r += v * w
        daily.append(r / 100.0)
    v = np.array(daily)
    mu, sd = v.mean(), v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    return v, mu, mu * 244, mu / (sd / np.sqrt(len(v))), (v > 0).mean() * 100, dd


def main():
    t = build()
    print('券日 %d，%d 只\n' % (len(t), t['sym'].nunique()))
    print('%-8s %-10s %10s %9s %7s %7s %8s' %
          ('下沿', '出场', '日均', '年化', 't', '胜率', '回撤'))
    store = {}
    for lo in [-4.0, -6.0, -8.0]:
        for sc, lab in (('e931', '09:31 全卖'), ('e1000', '10:00 全卖'),
                        ('band', '深>=1.5→10:00'), ('band2', '深>=2.0→10:30')):
            v, mu, ann, tv, wr, dd = run(t, lo, 5, sc)
            store[(lo, sc)] = v
            mark = ' ←现行' if lo == -6.0 and sc == 'e931' else ''
            print('%-8s %-10s %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%%%s'
                  % ('%.0f%%' % lo, lab, mu, ann, tv, wr, dd, mark))
        print()

    base = store[(-6.0, 'e931')]
    print('相对现行（-6% / 09:31 全卖）：')
    for k in [(-6.0, 'band'), (-6.0, 'band2'), (-6.0, 'e1000'),
              (-8.0, 'e931'), (-4.0, 'e931'), (-8.0, 'band')]:
        d = store[k] - base
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('  下沿 %.0f%% %-12s 日均差 %+.4f%%  t=%+.2f  逐日赢 %.1f%%'
              % (k[0], k[1], d.mean(), tv, (d > 0).mean() * 100))


if __name__ == '__main__':
    main()