# coding=utf-8
"""转债做市 · 价差带上限（G 段）

13:56-14:01 实盘：按流动性挑券、挂在买一价，5 分钟 0 成交。
原因不是价格不够好，是**排队**：买一价上本来就有一堆单，我们排最后，
有人砸下来也先成交别人的。回测里"买一被砸到就当我成交"是错误假设。

真实机制：挂在买一价 → 只有把买一那档全部吃掉才轮到我 → 稀薄；
往上抬 1~3 个最小变动价位 → 我就是买一，任何一笔市价卖单都先打我 → 成交变密。

本脚本改用「成交价 px」判定（有成交发生在我的价位或更差才算我成交），
比 bp0/ap0 的口径更接近柜台回报。同时测抬价 1/2/3 tick 的代价。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet'
FEE_BP = 1.0
TICK = 0.001          # 转债最小变动价位（元）


def load():
    df = pd.read_parquet(P, columns=['sym', 'ts', 'px', 'bp0', 'bv0', 'ap0', 'av0'])
    df = df[(df['bp0'] > 0) & (df['ap0'] > 0) & (df['ap0'] >= df['bp0']) & (df['px'] > 0)]
    df['date'] = df['ts'].dt.date
    df['hm'] = df['ts'].dt.hour * 60 + df['ts'].dt.minute + df['ts'].dt.second / 60.0
    df = df[(df['hm'] >= 9 * 60 + 31) & (df['hm'] <= 14 * 60 + 50)]
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim_day(g, lift_tick, hold_sec, stop_bp, min_spread_bp, max_rounds, wait_sec, max_spread_bp=999.0):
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
        buy_px = bp0[i] + lift_tick * TICK
        if buy_px >= ap0[i]:
            i += 1                      # 抬过头就变成主动买单，不算做市
            continue
        t_buy = hm[i]
        fill = -1
        for k in range(i, min(n, i + 1200)):
            if px[k] <= buy_px:         # 有成交打在我的价位或更低 → 我成交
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
            held = (hm[k] - t_sell) * 60.0
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                done = k
                exit_px = bp0[k]
                break
            if held >= hold_sec:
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
    lift = kw.get('lift_tick', 0)
    hold = kw.get('hold_sec', 60)
    stop = kw.get('stop_bp', 35.0)
    min_sp = kw.get('min_spread_bp', 8.0)
    maxr = kw.get('max_rounds', 20)
    wait = kw.get('wait_sec', 60)
    maxsp = kw.get('max_spread_bp', 999.0)
    nets, secs, days = [], [], set()
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        r = sim_day(g, lift, hold, stop, min_sp, maxr, wait, maxsp)
        if r:
            days.add(day)
            nets.extend([x[0] for x in r])
            secs.extend([x[1] for x in r])
    if not nets:
        print('%-34s 无成交' % name)
        return None
    nets = np.array(nets)
    n = len(nets)
    mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    rpd = n / float(len(days))
    print('%-34s 轮数 %5d 日均 %6.1f 单轮 %+7.2fbp t=%+6.2f 中位 %+6.2fbp '
          '胜率 %4.1f%% 均持 %4.0f秒 日均盈亏 %+6.0f元'
          % (name, n, rpd, mu, t, np.median(nets), (nets > 0).mean() * 100,
             np.mean(secs), mu * 1e-4 * rpd * 4000))
    return mu, rpd


if __name__ == '__main__':
    df = load()
    print('tick %d 条，%d 只，%d 日' % (len(df), df['sym'].nunique(), df['date'].nunique()))
    cfgs = [
        ('G1 抬3tick/上限12bp', dict(lift_tick=3, max_spread_bp=12.0, hold_sec=90)),
        ('G2 抬3tick/上限15bp', dict(lift_tick=3, max_spread_bp=15.0, hold_sec=90)),
        ('G3 抬3tick/上限18bp', dict(lift_tick=3, max_spread_bp=18.0, hold_sec=90)),
        ('G4 抬3tick/上限40bp', dict(lift_tick=3, max_spread_bp=40.0, hold_sec=90)),
        ('G5 抬2tick/上限12bp', dict(lift_tick=2, max_spread_bp=12.0, hold_sec=90)),
        ('G6 抬3tick/上限12bp/门槛10', dict(lift_tick=3, max_spread_bp=12.0, hold_sec=90, min_spread_bp=10.0)),
        ('G7 抬3tick/上限12bp/60秒出', dict(lift_tick=3, max_spread_bp=12.0, hold_sec=60)),
    ]
    for name, kw in cfgs:
        run(df, name, **kw)
