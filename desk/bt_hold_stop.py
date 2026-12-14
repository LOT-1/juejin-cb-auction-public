# coding=utf-8
"""Z6：10:00 长持 + 盘中止损，能否保住收益、砍掉波动

Z5 显示 10:00 卖单笔 +110.7bp（09:31 是 +59.7bp），但日波动 1.32% vs 0.59%，
最差日 -1.30% vs -0.71%。增量的中位数只有 +15.6bp——收益靠少数大涨日。
那么给它加一条盘中止损（跌破开盘价 X% 就撤），应该能把左尾砍掉而不伤右尾。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0
SLIP_BP = 8.0
CAP, W_MAX = 0.90, 0.45


def load_paths(syms_dates):
    """只取出被选中券日的 09:30-10:00 路径，省内存"""
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'h', 'l', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0) & (df['hhmm'] >= 930) & (df['hhmm'] <= 1000)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    key = set((str(s), d) for s, d in syms_dates)
    df = df[[ (str(s), d) in key for s, d in zip(df['sym'], df['date'])]]
    out = {}
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.sort_values('hhmm')
        out[(str(sym), day)] = (float(g['o'].values[0]),
                                g['h'].values.astype(float),
                                g['l'].values.astype(float),
                                g['c'].values.astype(float))
    return out


def sim(paths, picks, stop, hold='1000'):
    """stop=None 表示不止损。返回逐笔净收益(bp)"""
    res = []
    for _, r in picks.iterrows():
        key = (str(r['sym']), r['date'])
        if key not in paths:
            continue
        op, hi, lo, cl = paths[key]
        if op <= 0:
            continue
        exit_px = cl[-1] if len(cl) else op
        if stop is not None:
            thr = op * (1.0 - stop)
            for i in range(len(lo)):
                if lo[i] <= thr:
                    exit_px = thr            # 触价即走（保守假设按止损价成交）
                    break
        res.append(((exit_px / op - 1.0) * 1e4 - FEE_BP - SLIP_BP, r['date']))
    return res


def stat_of(res):
    per = {}
    for v, day in res:
        per.setdefault(day, []).append(v)
    daily = []
    for day, vs in per.items():
        w = min(CAP / len(vs), W_MAX)
        daily.append(sum(vs) * w / 100.0)
    v = np.array(daily)
    mu, sd = v.mean(), v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    sharpe = mu / sd if sd > 0 else 0
    return mu, mu * 244, mu / (sd / np.sqrt(len(v))), sharpe, v.min(), dd, (v > 0).mean() * 100


def main():
    import bt_exit_verify as V
    from bt_exit_band import build
    t = build()
    picks = V.picks_table(t)
    paths = load_paths(zip(picks['sym'], picks['date']))
    print('路径 %d 条，选中 %d 笔、%d 日\n' % (len(paths), len(picks), picks['date'].nunique()))

    print('%-16s %10s %9s %7s %8s %9s %8s %8s' %
          ('方案', '日均', '年化', 't', '夏普/日', '最差日', '回撤', '胜率'))
    rows = {}
    cases = [('09:31 卖（现行）', None, '931'),
             ('10:00 无止损', None, '1000'),
             ('10:00 止损-0.4%', 0.004, '1000'),
             ('10:00 止损-0.6%', 0.006, '1000'),
             ('10:00 止损-0.8%', 0.008, '1000'),
             ('10:00 止损-1.0%', 0.010, '1000'),
             ('10:00 止损-1.5%', 0.015, '1000')]
    for lab, stop, hold in cases:
        if hold == '931':
            vals = [((t[(t['sym'] == str(r['sym'])) & (t['date'] == r['date'])]['n931'].values[0]), r['date'])
                    for _, r in picks.iterrows() if len(t[(t['sym'] == str(r['sym'])) & (t['date'] == r['date'])])]
        else:
            vals = sim(paths, picks, stop, hold)
        s = stat_of(vals)
        rows[lab] = s
        print('%-16s %+9.4f%% %+8.1f%% %+7.2f %8.3f %+8.3f%% %7.2f%% %7.1f%%'
              % (lab, s[0], s[1], s[2], s[3], s[4], s[5], s[6]))

    base = rows['09:31 卖（现行）'][0]
    print('\n相对现行提升：')
    for lab, s in rows.items():
        if lab.startswith('09:31'):
            continue
        print('  %-16s %+7.1f%%' % (lab, (s[0] / base - 1) * 100))


if __name__ == '__main__':
    main()