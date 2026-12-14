# coding=utf-8
"""09:30 开盘承接（P 段）：把唯一还活着的边际用 109 天放大复核

早前小样本测到"09:30-09:31 低开反转 +34.4bp/笔 t=7.77"。这是全线唯一正期望。
但样本量小，必须用 109 日 × 317 只重新验，并按低开幅度分层——
如果只有"深低开"才有这个效应，那就只能做深低开；如果全部为正，才可以放开做。

同时测三个变体，决定实盘怎么下单：
  P1 09:30 开盘价买、09:31 卖出
  P2 09:30 开盘价买、10:00 卖出
  P3 09:30 开盘价买、收盘 14:50 卖出
另外测隔夜：14:50 买、次日 09:31 卖（这条不是日内，但要知道有没有钱在里头）。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0


def main():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'h', 'l', 'c'])
    df = df[(df['l'] > 0) & (df['c'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    days = sorted(df['date'].unique())
    print('分钟线 %d 条，%d 只，%d 交易日' % (len(df), df['sym'].nunique(), len(days)))

    rows = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        if len(hh) < 30:
            continue
        # 前收：用当日开盘价相对上一交易日收盘算缺口太麻烦，这里用"当日第一根之前的日线"不可得，
        # 改用当日开盘价 vs 前一日最后一根收盘（在下面按 sym 拼）
        i_e = np.searchsorted(hh, 1450)
        if i_e >= len(hh):
            continue
        i_31 = max(0, np.searchsorted(hh, 931) - 1)
        i_10 = max(0, np.searchsorted(hh, 1000) - 1)
        rows.append((sym, day, g['o'].values[0], g['c'].values[i_31],
                     g['c'].values[i_10], g['c'].values[i_e]))
    t = pd.DataFrame(rows, columns=['sym', 'date', 'op', 'c931', 'c1000', 'c1450'])
    t = t.sort_values(['sym', 'date'])
    t['prev_c'] = t.groupby('sym')['c1450'].shift(1)          # 前一日收盘
    t = t.dropna(subset=['prev_c'])
    t['gap_bp'] = (t['op'] / t['prev_c'] - 1.0) * 1e4
    t['r931'] = (t['c931'] / t['op'] - 1.0) * 1e4 - FEE_BP
    t['r1000'] = (t['c1000'] / t['op'] - 1.0) * 1e4 - FEE_BP
    t['r1450'] = (t['c1450'] / t['op'] - 1.0) * 1e4 - FEE_BP
    print('可用券日 %d（%d 只 × %d 日）' % (len(t), t['sym'].nunique(), t['date'].nunique()))

    def line(mask, label):
        sub = t[mask]
        if len(sub) < 50:
            print('%-28s 样本 %d 太少' % (label, len(sub)))
            return
        out = [label, '%5d' % len(sub), '日均 %5.1f' % (len(sub) / float(t['date'].nunique()))]
        for col, nm in (('r931', '09:31'), ('r1000', '10:00'), ('r1450', '14:50')):
            v = sub[col].values
            mu = v.mean()
            tt = mu / (v.std(ddof=1) / np.sqrt(len(v)))
            out.append('%s %+7.2fbp t=%+5.1f 胜%4.1f%%' % (nm, mu, tt, (v > 0).mean() * 100))
        print('  '.join(out))

    print('\n=== 按开盘缺口分层（买入=当日开盘价）===')
    bins = [(-1e9, -150), (-150, -80), (-80, -30), (-30, 0), (0, 30), (30, 1e9)]
    names = ['低开>1.5%', '低开0.8~1.5%', '低开0.3~0.8%', '低开0~0.3%',
             '高开0~0.3%', '高开>0.3%']
    for (lo, hi), nm in zip(bins, names):
        line((t['gap_bp'] > lo) & (t['gap_bp'] <= hi), nm)
    print('\n=== 全样本 ===')
    line(t['gap_bp'].notna(), '全部')

    print('\n=== 隔夜（14:50 买 → 次日 09:31 卖）===')
    t['next_op'] = t.groupby('sym')['op'].shift(-1)
    t['next_931'] = t.groupby('sym')['c931'].shift(-1)
    ov = t.dropna(subset=['next_931'])
    v = (ov['next_931'] / ov['c1450'] - 1.0).values * 1e4 - FEE_BP
    print('  笔数 %d 单笔 %+7.2fbp t=%+5.1f 中位 %+6.1f 胜率 %4.1f%%'
          % (len(v), v.mean(), v.mean() / (v.std(ddof=1) / np.sqrt(len(v))),
             np.median(v), (v > 0).mean() * 100))


if __name__ == '__main__':
    main()