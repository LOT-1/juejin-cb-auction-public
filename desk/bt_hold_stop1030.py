# coding=utf-8
"""Z13：10:30 长持 + 盘中止损（重跑 Z6，把出场从 10:00 推到 10:30）

Z6 的结论是"止损全是净损耗"，但那是 10:00 出场。出场推到 10:30，多出的 30 分钟
暴露更久，止损的诱惑更大，必须重测一遍——否则就是拿旧结论给新参数背书。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

import bt_exit_band as Z
import bt_exit_verify as V

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP, SLIP_BP = 2.0, 8.0
CAP, W_MAX = 0.90, 0.45


def load_paths(syms_dates, end_hm=1030):
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'h', 'l', 'c'])
    df = df[(df['c'] > 0) & (df['o'] > 0) & (df['hhmm'] >= 930) & (df['hhmm'] <= end_hm)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    key = set((str(s), d) for s, d in syms_dates)
    df = df[[(str(s), d) in key for s, d in zip(df['sym'], df['date'])]]
    out = {}
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.sort_values('hhmm')
        out[(str(sym), day)] = (float(g['o'].values[0]),
                                g['l'].values.astype(float),
                                g['c'].values.astype(float))
    return out


def sim(paths, picks, stop):
    res = []
    for _, r in picks.iterrows():
        key = (str(r['sym']), r['date'])
        if key not in paths:
            continue
        op, lo, cl = paths[key]
        if op <= 0 or not len(cl):
            continue
        exit_px = cl[-1]
        if stop is not None:
            thr = op * (1.0 - stop)
            for i in range(len(lo)):
                if lo[i] <= thr:
                    exit_px = thr          # 乐观：按止损价成交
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
    return mu, mu * 244, mu / (sd / np.sqrt(len(v))), v.min(), dd, (v > 0).mean() * 100


def main():
    t = Z.build()
    picks = V.picks_table(t)
    paths = load_paths(zip(picks['sym'], picks['date']), 1030)
    print('选中 %d 笔、%d 日\n' % (len(picks), picks['date'].nunique()))
    print('%-18s %10s %9s %7s %9s %8s %8s' %
          ('方案', '日均', '年化', 't', '最差日', '回撤', '胜率'))

    cases = [('09:31（对照）', None, 931),
             ('10:30 无止损', None, 1030),
             ('10:30 止损-0.4%', 0.004, 1030),
             ('10:30 止损-0.6%', 0.006, 1030),
             ('10:30 止损-0.8%', 0.008, 1030),
             ('10:30 止损-1.0%', 0.010, 1030),
             ('10:30 止损-1.5%', 0.015, 1030),
             ('10:30 止损-2.0%', 0.020, 1030)]
    out = {}
    for lab, stop, hm in cases:
        if hm == 931:
            vals = [(t[(t['sym'] == str(r['sym'])) & (t['date'] == r['date'])]['n931'].values[0],
                     r['date']) for _, r in picks.iterrows()
                    if len(t[(t['sym'] == str(r['sym'])) & (t['date'] == r['date'])])]
        else:
            vals = sim(paths, picks, stop)
        s = stat_of(vals)
        out[lab] = s
        print('%-18s %+9.4f%% %+8.1f%% %+7.2f %+8.2f%% %7.2f%% %7.1f%%'
              % (lab, s[0], s[1], s[2], s[3], s[4], s[5]))

    base = out['10:30 无止损'][0]
    print('\n每个止损相对"10:30 无止损"的代价：')
    for lab, s in out.items():
        if lab.startswith('10:30 无') or lab.startswith('09:31'):
            continue
        print('  %-18s %+7.1f%%  %s' % (lab, (s[0] / base - 1) * 100,
                                        '更差' if s[0] < base else '更好'))


if __name__ == '__main__':
    main()