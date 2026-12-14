# coding=utf-8
"""转债做市 · 入场质量（H 段）：把"超时亏损"挡在买之前

账本给的结论很硬：81 轮里，
  挂卖成交 60 轮 +2.41bp（胜率 63%）
  超时     17 轮 -11.76bp（胜率 12%）
  止损      4 轮 -46.87bp（胜率 0%）
利润全在"能挂出去"，亏损全在"买进来之后价格接着跌"。
所以这一轮不再调出场参数，改测**入场**：买之前看一眼最近 30/60/120 秒的中价方向，
正在往下砸的券先不接。

口径沿用 F/G 段（成交价 px 判成交，比 bp0/ap0 更接近柜台回报）：
  挂在 bp0+lift*tick，只有当真实成交价打到我这个价位或更低才算我成交。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet'
FEE_BP = 1.0
TICK = 0.001


def load():
    df = pd.read_parquet(P, columns=['sym', 'ts', 'px', 'bp0', 'bv0', 'ap0', 'av0'])
    df = df[(df['bp0'] > 0) & (df['ap0'] > 0) & (df['ap0'] >= df['bp0']) & (df['px'] > 0)]
    df['date'] = df['ts'].dt.date
    df['hm'] = df['ts'].dt.hour * 60 + df['ts'].dt.minute + df['ts'].dt.second / 60.0
    df = df[(df['hm'] >= 9 * 60 + 31) & (df['hm'] <= 14 * 60 + 50)]
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim_day(g, lift_tick=3, hold_sec=90, stop_bp=35.0, min_spread_bp=8.0,
            max_rounds=30, wait_sec=60, max_spread_bp=15.0,
            mom_bars=0, mom_bp=0.0, calm_bp=0.0):
    px = g['px'].values
    bp0 = g['bp0'].values
    ap0 = g['ap0'].values
    hm = g['hm'].values.astype(float)
    n = len(bp0)
    out = []
    i = 0
    while i < n and len(out) < max_rounds:
        sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
        if sp < min_spread_bp or sp > max_spread_bp:
            i += 1
            continue
        if mom_bars > 0 and i >= mom_bars:
            ret = (px[i] / px[i - mom_bars] - 1.0) * 1e4
            if ret < -mom_bp:            # 正在往下砸，不接
                i += 1
                continue
            if calm_bp > 0 and abs(ret) > calm_bp:   # 波动过大，报价不可信
                i += 1
                continue
        buy_px = bp0[i] + lift_tick * TICK
        if buy_px >= ap0[i]:
            i += 1
            continue
        t_buy = hm[i]
        fill = -1
        for k in range(i, min(n, i + 1200)):
            if px[k] <= buy_px:
                fill = k
                break
            if hm[k] - t_buy > wait_sec / 60.0:
                break
        if fill < 0:
            i += 1
            continue
        sell_px = ap0[fill]
        t_sell = hm[fill]
        done = -1
        exit_px = 0.0
        for k in range(fill + 1, n):
            if px[k] >= sell_px:
                done = k
                exit_px = sell_px
                break
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                done = k
                exit_px = bp0[k]
                break
            if (hm[k] - t_sell) * 60.0 >= hold_sec:
                done = k
                exit_px = bp0[k]
                break
        if done < 0:
            break
        net = (exit_px / buy_px - 1.0) * 1e4 - 2.0 * FEE_BP
        out.append((net, (hm[done] - t_buy) * 60.0))
        i = done + 1
    return out


def run(df, name, **kw):
    nets, secs, days = [], [], set()
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        r = sim_day(g, **kw)
        if r:
            days.add(day)
            nets.extend([x[0] for x in r])
            secs.extend([x[1] for x in r])
    if not nets:
        print('%-40s 无成交' % name)
        return None
    nets = np.array(nets)
    n = len(nets)
    mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    rpd = n / float(len(days))
    print('%-40s 轮数 %5d 日均 %6.1f 单轮 %+7.2fbp t=%+6.2f 中位 %+6.2fbp '
          '胜率 %4.1f%% 均持 %4.0f秒'
          % (name, n, rpd, mu, t, np.median(nets),
             (nets > 0).mean() * 100, np.mean(secs)))
    return mu, rpd, n


if __name__ == '__main__':
    df = load()
    print('tick %d 条，%d 只，%d 日' % (len(df), df['sym'].nunique(), df['date'].nunique()))
    base = dict(lift_tick=3, hold_sec=90, max_spread_bp=15.0, min_spread_bp=8.0)
    cfgs = [
        ('H0 基线 v19.8', dict(base)),
        ('H1 60秒价不跌超10bp才买', dict(base, mom_bars=20, mom_bp=10.0)),
        ('H2 60秒价不跌超20bp才买', dict(base, mom_bars=20, mom_bp=20.0)),
        ('H3 30秒价不跌超10bp才买', dict(base, mom_bars=10, mom_bp=10.0)),
        ('H4 120秒价不跌超20bp才买', dict(base, mom_bars=40, mom_bp=20.0)),
        ('H5 抬1tick+60秒不跌10bp', dict(base, lift_tick=1, mom_bars=20, mom_bp=10.0)),
        ('H6 抬2tick+60秒不跌10bp', dict(base, lift_tick=2, mom_bars=20, mom_bp=10.0)),
        ('H7 60秒不跌10bp+只做8-12bp', dict(base, mom_bars=20, mom_bp=10.0, max_spread_bp=12.0)),
        ('H8 60秒波动须<25bp才买', dict(base, mom_bars=20, calm_bp=25.0)),
        ('H9 60秒不跌10bp+波动<40bp', dict(base, mom_bars=20, mom_bp=10.0, calm_bp=40.0)),
        ('H10 60秒不跌10bp+持180秒', dict(base, mom_bars=20, mom_bp=10.0, hold_sec=180)),
        ('H11 60秒不跌10bp+不设价差上限', dict(base, mom_bars=20, mom_bp=10.0, max_spread_bp=999.0)),
    ]
    for nm, kw in cfgs:
        run(df, nm, **kw)