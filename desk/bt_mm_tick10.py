# coding=utf-8
"""转债做市 · 排队厚度 & 微动量（M 段）

L 段证明出场无解、价格无均值回归。剩下的变量只有入场。
I 段用的是 OBI（相对失衡）。这一段换两个绝对量指标：
  av0 卖一排队量：我们卖出时排在谁后面。av0 越薄，我们越容易被吃掉。
  bv0 买一排队量：我们买进来时下面垫了多少人。bv0 越厚，越有人接我们的货。
这两个量在 OBI 里有交叉，但绝对水平是 OBI 丢掉的独立信息。

另外顺手测一个完全不同的东西：不当作市做，把 OBI 当**方向信号**直接做多
（买在卖一、持 N 秒、按买一跑）。如果 OBI 真有预测力，这条路应该能过 2bp 往返费。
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
    tot = (df['bv0'] + df['av0']).replace(0, np.nan)
    df['obi'] = ((df['bv0'] - df['av0']) / tot).fillna(0.0)
    # 每只券每日内部的排队量分位（0~1，越小越薄）
    g = df.groupby(['sym', 'date'])
    df['av_r'] = g['av0'].rank(pct=True)
    df['bv_r'] = g['bv0'].rank(pct=True)
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim_day(g, lift_tick=3, hold_sec=90, stop_bp=35.0, min_spread_bp=8.0,
            max_spread_bp=15.0, max_rounds=30, wait_sec=60,
            obi_min=0.0, vol_cap=60.0, av_max=1.1, bv_min=-0.1):
    px, bp0, ap0, obi = g['px'].values, g['bp0'].values, g['ap0'].values, g['obi'].values
    av_r, bv_r = g['av_r'].values, g['bv_r'].values
    hm = g['hm'].values.astype(float)
    n = len(bp0)
    out = []
    i = 0
    while i < n and len(out) < max_rounds:
        sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
        if sp < min_spread_bp or sp > max_spread_bp or obi[i] < obi_min:
            i += 1; continue
        if av_r[i] > av_max or bv_r[i] < bv_min:
            i += 1; continue
        if vol_cap > 0 and i >= 20:
            lo, hi = px[i - 20:i + 1].min(), px[i - 20:i + 1].max()
            if lo > 0 and (hi - lo) / lo * 1e4 > vol_cap:
                i += 1; continue
        buy_px = bp0[i] + lift_tick * TICK
        if buy_px >= ap0[i]:
            i += 1; continue
        t0 = hm[i]; fill = -1
        for k in range(i, min(n, i + 1200)):
            if px[k] <= buy_px:
                fill = k; break
            if hm[k] - t0 > wait_sec / 60.0:
                break
        if fill < 0:
            i += 1; continue
        sell_px = ap0[fill]
        done, exit_px = -1, 0.0
        for k in range(fill + 1, n):
            if px[k] >= sell_px:
                done, exit_px = k, sell_px; break
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                done, exit_px = k, bp0[k]; break
            if (hm[k] - hm[fill]) * 60.0 >= hold_sec:
                done, exit_px = k, bp0[k]; break
        if done < 0:
            break
        out.append((exit_px / buy_px - 1.0) * 1e4 - 2.0 * FEE_BP)
        i = done + 1
    return out


def mom_day(g, obi_min=0.5, tp_bp=10.0, sl_bp=20.0, hold_sec=120, max_rounds=20):
    """微动量：买在卖一（主动吃），涨到 tp 或跌破 sl 或超时，按买一跑"""
    px, bp0, ap0, obi = g['px'].values, g['bp0'].values, g['ap0'].values, g['obi'].values
    hm = g['hm'].values.astype(float)
    n = len(bp0)
    out = []
    i = 0
    while i < n and len(out) < max_rounds:
        if obi[i] < obi_min:
            i += 1; continue
        buy_px = ap0[i]
        if buy_px <= 0:
            i += 1; continue
        t0 = hm[i]; done, exit_px = -1, 0.0
        for k in range(i + 1, n):
            if bp0[k] >= buy_px * (1.0 + tp_bp * 1e-4):
                done, exit_px = k, bp0[k]; break
            if bp0[k] <= buy_px * (1.0 - sl_bp * 1e-4):
                done, exit_px = k, bp0[k]; break
            if (hm[k] - hm[i]) * 60.0 >= hold_sec:
                done, exit_px = k, bp0[k]; break
        if done < 0:
            break
        out.append((exit_px / buy_px - 1.0) * 1e4 - 2.0 * FEE_BP)
        i = done + 1
    return out


def run(df, name, fn=sim_day, **kw):
    nets, days = [], set()
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        r = fn(g, **kw)
        if r:
            days.add(day); nets.extend(r)
    if not nets:
        print('%-44s 无成交' % name); return
    nets = np.array(nets); n = len(nets); mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    print('%-44s 轮数 %5d 日均 %6.1f 单轮 %+7.2fbp t=%+6.1f 中位 %+6.2f 胜率 %4.1f%%'
          % (name, n, n / float(len(days)), mu, t, np.median(nets), (nets > 0).mean() * 100))


if __name__ == '__main__':
    df = load()
    print('av0 分位均值 %.2f；bv0 分位均值 %.2f' % (df['av_r'].mean(), df['bv_r'].mean()))
    print('\n=== M1 卖一排队厚度 ===')
    run(df, 'M0 基准（OBI>0 + 波动<60）')
    for q, nm in ((0.20, 'M1a av0 最薄 20%'), (0.40, 'M1b av0 最薄 40%'),
                  (0.60, 'M1c av0 最薄 60%')):
        run(df, nm, av_max=q)
    run(df, 'M1d 只做 av0 最厚 20%（对照）', av_max=1.1)
    print('\n=== M2 买一排队厚度 ===')
    for q, nm in ((0.60, 'M2a bv0 最厚 40%'), (0.80, 'M2b bv0 最厚 20%')):
        run(df, nm, bv_min=q)
    print('\n=== M3 组合 ===')
    run(df, 'M3a OBI>0.3 + av0 薄40%', obi_min=0.3, av_max=0.40)
    run(df, 'M3b OBI>0.3 + av0薄40% + bv0厚40%', obi_min=0.3, av_max=0.40, bv_min=0.60)
    run(df, 'M3c OBI>0.3 + bv0厚40%', obi_min=0.3, bv_min=0.60)
    print('\n=== M4 微动量（OBI 当方向信号，主动吃）===')
    for ob in (0.3, 0.5, 0.7, 0.9):
        run(df, 'M4 OBI>%.1f 买入持120秒' % ob, fn=mom_day, obi_min=ob)
    run(df, 'M4b OBI>0.7 + 止盈6bp', fn=mom_day, obi_min=0.7, tp_bp=6.0)
    run(df, 'M4c OBI>0.7 + 持30秒', fn=mom_day, obi_min=0.7, hold_sec=30)