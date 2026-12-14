# coding=utf-8
"""转债做市 · 缩短持有期（E 段）

前两轮（bt_mm_tick.py / bt_mm_tick2.py）证实：8bp 起的被动做市单轮 -12bp，
抬门槛只减笔数、不改亏损率。实盘 v19.6 只有 4 轮、合计 +0.62 元，
根本原因是"卖单不设 TTL、死等卖一"，8 个槽位被 7 只库存占满，
买腿直接停摆 —— 这才是用户看到的"没有持续交易"。

本脚本要回答的是：把卖单 30/45/60/120 秒不成交就按买一主动出（回收槽位），
单轮会亏多少、一天能做多少轮。持有期越短，逆向选择的漂移越吃不到。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet'
FEE_BP = 1.0


def load():
    df = pd.read_parquet(P, columns=['sym', 'ts', 'px', 'bp0', 'bv0', 'ap0', 'av0'])
    df = df[(df['bp0'] > 0) & (df['ap0'] > 0) & (df['ap0'] >= df['bp0'])]
    df['date'] = df['ts'].dt.date
    df['hm'] = df['ts'].dt.hour * 60 + df['ts'].dt.minute + df['ts'].dt.second / 60.0
    df = df[(df['hm'] >= 9 * 60 + 31) & (df['hm'] <= 14 * 60 + 50)]
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim_day(g, depth_bp, sell_bp, hold_min, stop_bp, min_spread_bp,
            max_rounds, wait_min):
    bp0 = g['bp0'].values
    ap0 = g['ap0'].values
    hm = g['hm'].values.astype(float)
    n = len(bp0)
    out = []
    i = 0
    while i < n and len(out) < max_rounds:
        sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
        if sp < min_spread_bp:
            i += 1
            continue
        buy_px = bp0[i] * (1.0 - depth_bp * 1e-4)
        t_buy = hm[i]
        fill = -1
        for k in range(i, min(n, i + 1200)):
            if ap0[k] <= buy_px or bp0[k] < buy_px * 0.9995:
                fill = k
                break
            if hm[k] - t_buy > wait_min:
                break
        if fill < 0:
            i += 1
            continue
        sell_px = ap0[fill] * (1.0 + sell_bp * 1e-4)
        t_sell = hm[fill]
        done = -1
        exit_px = 0.0
        for k in range(fill + 1, n):
            if bp0[k] >= sell_px:
                done = k
                exit_px = sell_px
                break
            held = hm[k] - t_sell
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                done = k
                exit_px = bp0[k]
                break
            if held >= hold_min:
                done = k
                exit_px = bp0[k]
                break
        if done < 0:
            break
        net = (exit_px / buy_px - 1.0) * 1e4 - 2.0 * FEE_BP
        out.append((net, hm[done] - t_buy))
        i = done + 1
    return out


def run(df, name, **kw):
    depth_bp = kw.get('depth_bp', 0.0)
    sell_bp = kw.get('sell_bp', 0.0)
    hold_min = kw.get('hold_min', 1.0)
    stop_bp = kw.get('stop_bp', 35.0)
    min_spread_bp = kw.get('min_spread_bp', 8.0)
    max_rounds = kw.get('max_rounds', 20)
    wait_min = kw.get('wait_min', 1.0)
    nets, mins, days = [], [], set()
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        r = sim_day(g, depth_bp, sell_bp, hold_min, stop_bp, min_spread_bp,
                    max_rounds, wait_min)
        if r:
            days.add(day)
            nets.extend([x[0] for x in r])
            mins.extend([x[1] for x in r])
    if not nets:
        print('%-30s 无成交' % name)
        return None
    nets = np.array(nets)
    n = len(nets)
    mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    rpd = n / float(len(days))
    print('%-30s 轮数 %5d  日均 %6.1f  单轮 %+7.2fbp  t=%+6.2f  中位 %+6.2fbp  平均持有 %4.1f 分  日均亏损 %+6.0f 元'
          % (name, n, rpd, mu, t, np.median(nets), np.mean(mins), mu * 1e-4 * rpd * 6000))
    return mu, rpd


if __name__ == '__main__':
    df = load()
    print('tick %d 条，%d 只，%d 个交易日' % (len(df), df['sym'].nunique(), df['date'].nunique()))
    cfgs = [
        ('E1 卖单超时 30 秒出', dict(hold_min=0.5)),
        ('E2 卖单超时 45 秒出', dict(hold_min=0.75)),
        ('E3 卖单超时 60 秒出', dict(hold_min=1.0)),
        ('E4 卖单超时 90 秒出', dict(hold_min=1.5)),
        ('E5 卖单超时 120 秒出', dict(hold_min=2.0)),
        ('E6 60秒 / 门槛12bp', dict(hold_min=1.0, min_spread_bp=12)),
        ('E7 60秒 / 门槛15bp', dict(hold_min=1.0, min_spread_bp=15)),
        ('E8 45秒 / 门槛12bp', dict(hold_min=0.75, min_spread_bp=12)),
        ('E9 60秒 / 挂深3bp / 门槛12', dict(hold_min=1.0, depth_bp=3, min_spread_bp=12)),
        ('E10 60秒 / 卖一+3bp / 门槛12', dict(hold_min=1.0, sell_bp=3, min_spread_bp=12)),
        ('E11 30秒 / 门槛12bp', dict(hold_min=0.5, min_spread_bp=12)),
        ('E12 60秒 / 等买30秒撤', dict(hold_min=1.0, wait_min=0.5)),
    ]
    for name, kw in cfgs:
        run(df, name, **kw)
