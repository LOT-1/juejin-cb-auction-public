# coding=utf-8
"""v60: 02 转债竞价的市场状态闸门实验（只做样本内诊断，不直接上生产）。

问题：09:25 低开反转在个股层面有正期望，但 12-22/23 这种全市场风险偏好骤降日，
单券低开只是 beta，不是错杀。实验：用当日定盘横截面（中位 gap、低开广度）与
截至昨日的等权转债指数趋势，决定是否跳过或减半当天的 A 段竞价仓位。
"""
from __future__ import print_function

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bt_clean as B


def daily_features(t):
    g = t.groupby('date')
    d = pd.DataFrame({
        'med_gap': g['gap'].median(),
        'breadth_pos': g['gap'].apply(lambda s: float((s > 0).mean())),
        'n': g['gap'].size(),
        'day_ret': g.apply(lambda x: float((x['close'] / x['prev'] - 1.0).median())),
    }).sort_index()
    d['idx'] = (1.0 + d['day_ret']).cumprod()
    d['mom5_prev'] = (d['idx'] / d['idx'].shift(5) - 1.0).shift(1)
    d['ma10_prev'] = d['idx'].rolling(10).mean().shift(1)
    d['below_ma10_prev'] = (d['idx'].shift(1) < d['ma10_prev']).astype(float)
    d['med_gap_prev'] = d['med_gap'].shift(1)
    return d


def run_gate(t, feat, gate_fn, scale_fn=None, col='n1030', **kw):
    out, take = [], []
    for day, gg in t.groupby('date'):
        v, nc, nt = B.run(pd.concat([gg]), col=col, **kw)  # 单日单组
        base = float(v[0])
        f = feat.loc[day]
        ok = gate_fn(f)
        sc = scale_fn(f) if (ok and scale_fn) else (1.0 if ok else 0.0)
        out.append(base * sc)
        take.append(sc if nt[0] else 0.0)
    return np.array(out), np.array(take)


def row(tag, v, take=None):
    mu, tv, wr, dd = B.stats(v)
    s = '%-34s 日均 %+7.4f%%  年化 %+7.1f%%  t %+5.2f  胜率 %4.1f%%  回撤 %6.2f%%' % (
        tag, mu, mu * 244, tv, wr, dd)
    if take is not None:
        s += '  平均暴露 %.2f' % take.mean()
    return s


def main():
    t = B.build_clean()
    f = daily_features(t)
    v0, _ = run_gate(t, f, lambda x: True)
    print('样本 %s ~ %s，%d 日' % (t['date'].min(), t['date'].max(), t['date'].nunique()))
    print(row('baseline', v0))
    print('\n--- 单条件：当日横截面 ---')
    for thr in (-0.8, -0.6, -0.5, -0.4, -0.3, -0.2, 0.0):
        v, tk = run_gate(t, f, lambda x, thr=thr: x['med_gap'] >= thr)
        print(row('med_gap >= %.1f' % thr, v, tk))
    for thr in (0.10, 0.15, 0.20, 0.25, 0.30):
        v, tk = run_gate(t, f, lambda x, thr=thr: x['breadth_pos'] >= thr)
        print(row('breadth_pos >= %.2f' % thr, v, tk))
    print('\n--- 单条件：昨日指数趋势 ---')
    for thr in (-0.02, -0.01, -0.005, 0.0, 0.005):
        v, tk = run_gate(t, f, lambda x, thr=thr: x['mom5_prev'] >= thr)
        print(row('mom5_prev >= %+.3f' % thr, v, tk))
    v, tk = run_gate(t, f, lambda x: x['below_ma10_prev'] == 0)
    print(row('prev idx >= MA10', v, tk))
    print('\n--- 组合 ---')
    rules = [
        ('gap>=-0.4 & mom5>=-0.01', lambda x: x['med_gap'] >= -0.4 and x['mom5_prev'] >= -0.01),
        ('gap>=-0.3 & mom5>=-0.005', lambda x: x['med_gap'] >= -0.3 and x['mom5_prev'] >= -0.005),
        ('gap>=-0.4 & aboveMA10', lambda x: x['med_gap'] >= -0.4 and x['below_ma10_prev'] == 0),
        ('gap>=-0.3 & breadth>=0.20', lambda x: x['med_gap'] >= -0.3 and x['breadth_pos'] >= 0.20),
    ]
    for nm, fn in rules:
        v, tk = run_gate(t, f, fn)
        print(row(nm, v, tk))
        # 前后半段
        n = len(v)
        print('   前半 %+.4f%%/日 t=%+.2f | 后半 %+.4f%%/日 t=%+.2f' % (
            v[:n // 2].mean(), B.stats(v[:n // 2])[1],
            v[n // 2:].mean(), B.stats(v[n // 2:])[1]))
    print('\n--- 弱市减半 ---')
    for nm, fn in rules:
        v, tk = run_gate(t, f, lambda x: True, scale_fn=lambda x, fn=fn: 1.0 if fn(x) else 0.5)
        print(row(nm.replace(' & ', ' & ') + ' (half)', v, tk))
    out = os.path.join(HERE, '..', 'research', 'v60_cb_regime.json')
    print('\nNOTE: 仅 %d 日样本，需滚动/样本外确认后再上生产。' % len(v0))


if __name__ == '__main__':
    main()