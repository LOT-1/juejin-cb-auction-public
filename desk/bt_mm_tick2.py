# coding=utf-8
"""做市第二组：只测"能不能不亏"，不追求笔数。

C0 组的结论是：无论挂多深，被动买在买一价都会被逆向选择吃掉
（654 轮/日、单轮 -12bp、92% 靠超时止损出场）。这组只在"已经被砸过"
的时刻进场，看逆向选择能不能变成均值回归。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet'
FEE_BP = 1.0


def load():
    df = pd.read_parquet(P, columns=['sym', 'ts', 'px', 'bp0', 'bv0', 'ap0', 'av0'])
    df = df[(df['bp0'] > 0) & (df['ap0'] >= df['bp0'])]
    df['date'] = df['ts'].dt.date
    df['hm'] = df['ts'].dt.hour * 60 + df['ts'].dt.minute
    df = df[(df['hm'] >= 9 * 60 + 31) & (df['hm'] <= 14 * 60 + 50)]
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim(g, dip_bp, look, hold_min, stop_bp, min_spread_bp, imb_min, max_rounds):
    bp0 = g['bp0'].values
    ap0 = g['ap0'].values
    bv0 = g['bv0'].values.astype(float)
    av0 = g['av0'].values.astype(float)
    n = len(bp0)
    out = []
    i = look
    while i < n and len(out) < max_rounds:
        sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
        if sp < min_spread_bp:
            i += 1
            continue
        ref = bp0[i - look:i].mean()
        if ref <= 0 or bp0[i] / ref - 1.0 > -dip_bp * 1e-4:
            i += 1
            continue            # 没被砸过，不做
        if imb_min > 0:
            if av0[i] <= 0 or bv0[i] / av0[i] < imb_min:
                i += 1
                continue        # 卖盘压倒，不接
        buy_px = bp0[i]
        fill = -1
        for k in range(i, min(n, i + 400)):
            if ap0[k] <= buy_px or bp0[k] < buy_px * 0.9995:
                fill = k
                break
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                fill = -2         # 又跌了，撤单不追
                break
        if fill == -2:
            i += 10
            continue
        if fill < 0:
            i += 60
            continue
        sell_px = ap0[fill]
        done, exit_px = -1, 0.0
        for k in range(fill + 1, n):
            if bp0[k] >= sell_px:
                done, exit_px = k, sell_px
                break
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                done, exit_px = k, bp0[k]
                break
            if g['hm'].values[k] - g['hm'].values[fill] >= hold_min:
                done, exit_px = k, bp0[k]
                break
        if done < 0:
            break
        out.append((exit_px / buy_px - 1.0) * 1e4 - 2.0 * FEE_BP)
        i = done + 1
    return out


def run(df, name, **kw):
    dip_bp = kw.get('dip_bp', 30)
    look = kw.get('look', 100)
    hold_min = kw.get('hold_min', 10)
    stop_bp = kw.get('stop_bp', 20)
    min_spread_bp = kw.get('min_spread_bp', 8)
    imb_min = kw.get('imb_min', 0)
    max_rounds = kw.get('max_rounds', 12)
    nets, days = [], set()
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 300:
            continue
        r = sim(g, dip_bp, look, hold_min, stop_bp, min_spread_bp, imb_min, max_rounds)
        if r:
            days.add(day)
            nets.extend(r)
    if not nets:
        print('%-30s 无样本' % name)
        return
    a = np.array(nets)
    n = len(a)
    mu = a.mean()
    t = mu / (a.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    print('%-30s 轮%5d 日均%5.1f 单轮%+6.2fbp t=%+5.2f 胜率%4.1f%% 中位%+6.1fbp'
          % (name, n, n / float(len(days)), mu, t, (a > 0).mean() * 100, np.median(a)))


if __name__ == '__main__':
    df = load()
    print('tick %d 条，%d 只，%d 日' % (len(df), df['sym'].nunique(), df['date'].nunique()))
    cfgs = [
        ('D1 砸30bp/5分 接', dict(dip_bp=30, look=100, hold_min=10)),
        ('D2 砸50bp/5分 接', dict(dip_bp=50, look=100, hold_min=10)),
        ('D3 砸80bp/5分 接', dict(dip_bp=80, look=100, hold_min=10)),
        ('D4 砸50bp/5分 + 买盘占优', dict(dip_bp=50, look=100, hold_min=10, imb_min=2)),
        ('D5 砸50bp/5分 + 持3分', dict(dip_bp=50, look=100, hold_min=3)),
        ('D6 砸50bp/15分 接', dict(dip_bp=50, look=300, hold_min=10)),
        ('D7 砸30bp/15分 + 门槛12', dict(dip_bp=30, look=300, hold_min=10, min_spread_bp=12)),
    ]
    for name, kw in cfgs:
        run(df, name, **kw)
