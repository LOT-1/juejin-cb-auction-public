# coding=utf-8
"""Q4：入池门槛 × 下单只数 的二维扫描（等权，不用倾斜）

动机：P1 分档显示 低开 0.3~0.8% 只有 +0.55bp、0~0.3% 是 -2.87bp，
而 -0.8~-1.5% 是 +16.2bp、<-1.5% 是 +44.7bp。现行门槛 -0.4% 把最差的档
也放进来了；但它同时贡献候选数量。这里同时扫门槛与只数，找真正的前沿。
所有格子都用等权（倾斜已被证伪为噪声）。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0
SLIP_BP = 8.0
GAP_LO = -0.06
AMT20_MIN = 2e7
P_MIN, P_MAX = 90.0, 250.0
RET1_FLOOR = -0.05
CAP = 0.90
W_GAP, W_MOM, W_AMT = 0.4, 0.4, 0.2


def build():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        if len(hh) < 30:
            continue
        i931 = max(0, np.searchsorted(hh, 931) - 1)
        recs.append({'sym': sym, 'date': day, 'op': float(g['o'].values[0]),
                     'c931': float(g['c'].values[i931]),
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
    t['net'] = (t['c931'] / t['op'] - 1.0) * 1e4 - FEE_BP - SLIP_BP
    return t


def zs(s):
    sd = s.std()
    return (s - s.mean()) / sd if sd and sd > 1e-12 else s * 0.0


def run(t, gap_hi_pct, n_orders):
    daily, cand = [], []
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= GAP_LO * 100) & (g['gap'] <= gap_hi_pct) &
              (g['amt20'] >= AMT20_MIN) & (g['prev'] >= P_MIN) & (g['prev'] <= P_MAX) &
              (g['ret1'] >= RET1_FLOOR * 100)]
        cand.append(len(c))
        if len(c) < 1:
            daily.append(0.0)
            continue
        sc = W_GAP * zs(-c['gap']) + W_MOM * zs(c['mom5']) + W_AMT * zs(c['amt20'])
        sub = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
        w = CAP / len(sub)
        daily.append(float((sub['net'].values * w).sum()) / 100.0)
    v = np.array(daily)
    mu, sd = v.mean(), v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    return mu, mu * 244, mu / (sd / np.sqrt(len(v))), (v > 0).mean() * 100, dd, np.mean(cand)


def main():
    t = build()
    print('券日 %d，%d 只，%d 日\n' % (len(t), t['sym'].nunique(), t['date'].nunique()))
    print('%-8s %-6s %10s %9s %7s %8s %8s %8s' %
          ('门槛', '只数', '日均', '年化', 't', '胜率', '回撤', '候选/日'))
    rows = []
    for hi in [-0.4, -0.6, -0.8, -1.0, -1.2]:
        for n in [4, 6, 8, 10]:
            mu, ann, tv, wr, dd, cn = run(t, hi, n)
            star = ''
            if hi == -0.4 and n == 6:
                star = '  ← 现行'
            print('%-8s %-6d %+9.4f%% %+8.1f%% %+7.2f %7.1f%% %7.2f%% %8.1f%s'
                  % ('%.1f%%' % hi, n, mu, ann, tv, wr, dd, cn, star))
            rows.append((hi, n, mu, tv))
        print()
    best = max(rows, key=lambda r: r[2])
    print('最优格子：门槛 %.1f%% × %d 只 → 日均 %+.4f%% (t=%.2f)' % (best[0], best[1], best[2], best[3]))
    cur = [r for r in rows if r[0] == -0.4 and r[1] == 6][0]
    print('相对现行：%+.1f%%' % ((best[2] / cur[2] - 1) * 100))


if __name__ == '__main__':
    main()