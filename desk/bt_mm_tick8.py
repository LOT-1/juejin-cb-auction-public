# coding=utf-8
"""转债做市 · 出场几何（J 段）：钱漏在"卖不掉"和"砍在最低点"

I 段已经证明入场端能挤出来的只有约 1bp（OBI + 波动闸），
而单轮均值仍 -4.5bp、中位数却 +0.67bp —— 意思是：**大多数轮是赚的，亏的是尾部**。
尾部的两个来源：
  1) 挂卖 90 秒没被吃，最后按买一砸出，等于白送一整个价差（账本 17 轮 -11.76bp）；
  2) -35bp 止损，正好砍在砸盘最深处（账本 4 轮 -46.87bp）。
所以这一段只测出场，把入场固定成 I 段最优组合。

让价卖：不等卖一被吃，直接把卖单挂在"卖一减 1~2 个 tick"。
  tick=0.001，10 元券 1 tick≈1bp、3 元券≈3bp。用 1bp 换成交概率，可能比等 90 秒划算得多。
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
    df['obi'] = ((df['bv0'] - df['av0']) /
                 (df['bv0'] + df['av0']).replace(0, np.nan)).fillna(0.0)
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim_day(g, lift_tick=3, hold_sec=90, stop_bp=35.0, min_spread_bp=8.0,
            max_spread_bp=15.0, max_rounds=30, wait_sec=60,
            obi_min=-9.9, vol_cap=0.0, sell_give=0, reasons=None):
    px, bp0, ap0, obi = g['px'].values, g['bp0'].values, g['ap0'].values, g['obi'].values
    hm = g['hm'].values.astype(float)
    n = len(bp0)
    out = []
    i = 0
    while i < n and len(out) < max_rounds:
        sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
        if sp < min_spread_bp or sp > max_spread_bp or obi[i] < obi_min:
            i += 1
            continue
        if vol_cap > 0 and i >= 20:
            lo, hi = px[i - 20:i + 1].min(), px[i - 20:i + 1].max()
            if lo > 0 and (hi - lo) / lo * 1e4 > vol_cap:
                i += 1
                continue
        buy_px = bp0[i] + lift_tick * TICK
        if buy_px >= ap0[i]:
            i += 1
            continue
        t0 = hm[i]
        fill = -1
        for k in range(i, min(n, i + 1200)):
            if px[k] <= buy_px:
                fill = k
                break
            if hm[k] - t0 > wait_sec / 60.0:
                break
        if fill < 0:
            i += 1
            continue
        sell_px = ap0[fill] - sell_give * TICK
        if sell_px <= buy_px:
            sell_px = ap0[fill]
        done, exit_px, why = -1, 0.0, 'none'
        for k in range(fill + 1, n):
            if px[k] >= sell_px:                              # 成交价打到我们的卖价
                done, exit_px, why = k, sell_px, 'ask'
                break
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                done, exit_px, why = k, bp0[k], 'stop'
                break
            if (hm[k] - hm[fill]) * 60.0 >= hold_sec:
                done, exit_px, why = k, bp0[k], 'timeout'
                break
        if done < 0:
            break
        net = (exit_px / buy_px - 1.0) * 1e4 - 2.0 * FEE_BP
        out.append((net, (hm[done] - t0) * 60.0, why))
        i = done + 1
    return out


def run(df, name, show_reason=False, **kw):
    nets, secs, whys, days = [], [], [], set()
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        r = sim_day(g, **kw)
        if r:
            days.add(day)
            nets.extend([x[0] for x in r])
            secs.extend([x[1] for x in r])
            whys.extend([x[2] for x in r])
    if not nets:
        print('%-40s 无成交' % name)
        return
    nets = np.array(nets)
    n = len(nets)
    mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    print('%-40s 轮数 %5d 日均 %6.1f 单轮 %+7.2fbp t=%+6.1f 中位 %+6.2f 胜率 %4.1f%% '
          '均持 %4.0f秒' % (name, n, n / float(len(days)), mu, t, np.median(nets),
                          (nets > 0).mean() * 100, np.mean(secs)))
    if show_reason:
        nets = np.array(nets)
        whys = np.array(whys)
        for w in ('ask', 'stop', 'timeout'):
            m = whys == w
            if m.sum():
                print('      %-8s %5d 轮 占比 %4.1f%%  均 %+7.2fbp  合计贡献 %+9.1fbp'
                      % (w, m.sum(), m.mean() * 100, nets[m].mean(), nets[m].sum()))
    return mu


if __name__ == '__main__':
    df = load()
    base = dict(lift_tick=3, min_spread_bp=8.0, max_spread_bp=15.0, hold_sec=90, stop_bp=35.0)
    good = dict(base, obi_min=0.0, vol_cap=60.0)      # I6：入场最优组合
    print('=== K0 出场原因分解（I6 入场）===')
    run(df, 'K0 基准：挂卖一，止损35，持90', show_reason=True, **good)
    print('\n=== K1 让价卖（不等成交，贴到卖一下方）===')
    run(df, 'K1 让 1 tick', **dict(good, sell_give=1))
    run(df, 'K2 让 2 tick', **dict(good, sell_give=2))
    run(df, 'K3 让 3 tick', **dict(good, sell_give=3))
    print('\n=== K4 止损宽度 ===')
    for s in (25.0, 50.0, 80.0, 150.0, 1e9):
        run(df, 'K4 止损 %s' % ('无' if s > 1e8 else '%.0fbp' % s), **dict(good, stop_bp=s))
    print('\n=== K5 持有期 ===')
    for h in (45, 60, 120, 180, 300):
        run(df, 'K5 持 %d 秒' % h, **dict(good, hold_sec=h))
    print('\n=== K6 让价 + 止损/持有 组合 ===')
    run(df, 'K6 让1 + 止损80 + 持120', **dict(good, sell_give=1, stop_bp=80.0, hold_sec=120))
    run(df, 'K7 让1 + 无止损 + 持120', **dict(good, sell_give=1, stop_bp=1e9, hold_sec=120))
    run(df, 'K8 让1 + 无止损 + 持180', **dict(good, sell_give=1, stop_bp=1e9, hold_sec=180))
    run(df, 'K9 让2 + 无止损 + 持120', **dict(good, sell_give=2, stop_bp=1e9, hold_sec=120))
    print('\n=== K10 最优组合的分解 ===')
    run(df, 'K10 让1+无止损+持120', show_reason=True,
        **dict(good, sell_give=1, stop_bp=1e9, hold_sec=120))
    run(df, 'K11 让2+无止损+持120', show_reason=True,
        **dict(good, sell_give=2, stop_bp=1e9, hold_sec=120))