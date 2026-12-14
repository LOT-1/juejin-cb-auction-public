# coding=utf-8
"""A 段仓位分配（Q 段）：等权 vs 按低开深度加权

现行：6 只等权 15%。但低开深度与收益是单调的（-0.5%→+30bp、-1.5%→+71bp、-2%→+87bp），
等权等于把最多的钱押在中不溜的券上。这一段在组合级比较几种分配：
  Q1 等权 15%×6（现行）
  Q2 按排名倾斜 25/20/15/12/10/8
  Q3 按 |gap| 比例分配（单只封顶 30%）
  Q4 按 |gap| 比例分配（单只封顶 25%）
  Q5 按预期收益（band 中位数）比例分配
评价口径与实盘一致：每天一篮子、合计 90% 敞口，日收益序列 → 年化 / 按日 t / 回撤。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0
SLIP_BP = 8.0
GAP_LO, GAP_HI = -0.06, -0.004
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


def pick_daily(t, n_orders=6):
    out = {}
    for day, g in t.groupby('date'):
        c = g[(g['gap'] >= GAP_LO * 100) & (g['gap'] <= GAP_HI * 100) &
              (g['amt20'] >= AMT20_MIN) & (g['prev'] >= P_MIN) & (g['prev'] <= P_MAX) &
              (g['ret1'] >= RET1_FLOOR * 100)]
        if not len(c):
            out[day] = c
            continue
        sc = W_GAP * zs(-c['gap']) + W_MOM * zs(c['mom5']) + W_AMT * zs(c['amt20'])
        out[day] = c.assign(score=sc).sort_values('score', ascending=False).head(n_orders)
    return out


def weights(kind, sub):
    n = len(sub)
    if n == 0:
        return np.array([])
    if kind == 'equal':
        w = np.ones(n)
    elif kind == 'rank':
        base = np.array([25, 20, 15, 12, 10, 8, 7, 6, 5, 4], dtype=float)[:n]
        w = base
    elif kind.startswith('gapcap'):
        cap = float(kind.replace('gapcap', '')) / 100.0
        a = np.abs(sub['gap'].values)
        w = a / a.sum()
        w = np.minimum(w, cap * n * 0)  # 先占位，下面统一夹顶
        w = np.abs(sub['gap'].values) / np.abs(sub['gap'].values).sum()
        return _cap_and_scale(w, cap)
    elif kind == 'edge':
        g = np.abs(sub['gap'].values)
        # 用分档中位数近似边际：≤-200bp 记 87、-150~-200 记 75、-100~-150 记 58、-80~-100 记 45
        val = np.where(g >= 2.0, 87.0,
                       np.where(g >= 1.5, 75.0,
                                np.where(g >= 1.2, 63.0,
                                         np.where(g >= 1.0, 52.0,
                                                  np.where(g >= 0.8, 45.0, 30.0)))))
        w = val / val.sum()
        return _cap_and_scale(w, 0.30)
    else:
        w = np.ones(n)
    w = w / w.sum()
    return w * CAP


def _cap_and_scale(w, cap):
    w = w / w.sum()
    for _ in range(20):
        over = w > cap
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        rest = ~over
        if rest.sum() == 0:
            break
        w[rest] += excess * w[rest] / w[rest].sum()
    return w * CAP


def evaluate(t, picks, kind, label):
    rows = []
    for day, sub in picks.items():
        if not len(sub):
            rows.append(0.0)
            continue
        w = weights(kind, sub)
        rows.append(float((sub['net'].values * w).sum()) / 100.0)   # 已经是净值口径
    v = np.array(rows)
    mu, sd = v.mean(), v.std(ddof=1)
    t_ = mu / (sd / np.sqrt(len(v)))
    cum = np.cumprod(1 + v / 100.0)
    peak = np.maximum.accumulate(cum)
    dd = ((cum / peak) - 1).min() * 100
    print('%-30s 日均 %+.4f%%  年化 %+6.1f%%  按日t %+5.2f  日胜率 %4.1f%%  回撤 %5.2f%%  累计 %+6.1f%%'
          % (label, mu, mu * 244, t_, (v > 0).mean() * 100, dd, (cum[-1] - 1) * 100))
    return mu


def main():
    t = build()
    picks = pick_daily(t, 6)
    print('券日 %d，%d 只，%d 日\n' % (len(t), t['sym'].nunique(), t['date'].nunique()))
    base = evaluate(t, picks, 'equal', 'Q1 等权 15%×6（现行）')
    print()
    r2 = evaluate(t, picks, 'rank', 'Q2 排名倾斜 25/20/15/12/10/8')
    r3 = evaluate(t, picks, 'gapcap30', 'Q3 |gap| 比例，单只封顶 30%')
    r4 = evaluate(t, picks, 'gapcap25', 'Q4 |gap| 比例，单只封顶 25%')
    r5 = evaluate(t, picks, 'edge', 'Q5 按分档预期收益比例')
    print('\n相对现行：Q2 %+.1f%%  Q3 %+.1f%%  Q4 %+.1f%%  Q5 %+.1f%%'
          % ((r2 / base - 1) * 100, (r3 / base - 1) * 100,
             (r4 / base - 1) * 100, (r5 / base - 1) * 100))


if __name__ == '__main__':
    main()