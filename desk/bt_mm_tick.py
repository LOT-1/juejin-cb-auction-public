# coding=utf-8
"""转债做市 · tick 级回测（C 方案的可行性验证）

数据：tick/cb_tick_5d.parquet，5 个交易日、1.43M 条 3 秒快照、5 档盘口。

规则（与实盘 _mm_cycle 同构，便于直接映射参数）：
  1. 买单挂在 买一价 × (1-depth_bp)，被动等成交
  2. 成交判据：之后任一 tick 的「卖一 <= 我的买价」或「买一 < 我的买价」
  3. 买到后立刻在 卖一价 × (1+sell_bp) 挂卖
  4. 卖单成交判据：之后任一 tick 的「买一 >= 我的卖价」
  5. 超时（hold_min）或浮亏超过 stop_bp → 按当时买一价主动出（这笔亏）
  6. 每轮净收益 = 卖出价/买入价 - 1 - 2*fee_bp

目的：找出"能连续成交、且每轮亏得最少"的参数组合。用户已明确选择 C，
所以这里不是论证要不要做，而是把成本压到最低。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet'
FEE_BP = 1.0          # 券商表：转债 0.1‰/边


def load():
    df = pd.read_parquet(P, columns=['sym', 'ts', 'px', 'bp0', 'bv0', 'ap0', 'av0'])
    df = df[(df['bp0'] > 0) & (df['ap0'] > 0) & (df['ap0'] >= df['bp0'])]
    df['date'] = df['ts'].dt.date
    df['hm'] = df['ts'].dt.hour * 60 + df['ts'].dt.minute
    df = df[(df['hm'] >= 9 * 60 + 31) & (df['hm'] <= 14 * 60 + 50)]
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim_day(g, depth_bp, sell_bp, hold_min, stop_bp, min_spread_bp,
            max_rounds, vol_cap_bp):
    """单券单日。返回 [(net_bp, minutes_held), ...]"""
    bp0 = g['bp0'].values
    ap0 = g['ap0'].values
    hm = g['hm'].values.astype(float)
    n = len(bp0)
    out = []
    i = 0
    while i < n and len(out) < max_rounds:
        # ---- 入场：找价差够的时刻 ----
        sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
        if sp < min_spread_bp:
            i += 1
            continue
        if vol_cap_bp > 0:
            j0 = max(0, i - 100)          # 约 5 分钟
            seg = bp0[j0:i + 1]
            if len(seg) > 20 and seg.mean() > 0:
                rv = np.abs(np.diff(np.log(seg))).sum() / len(seg) * 1e4
                if rv > vol_cap_bp:
                    i += 1
                    continue
        buy_px = bp0[i] * (1.0 - depth_bp * 1e-4)
        t_buy = hm[i]
        # ---- 等买单成交 ----
        fill = -1
        for k in range(i, min(n, i + 1200)):
            if ap0[k] <= buy_px or bp0[k] < buy_px * 0.9995:
                fill = k
                break
            if hm[k] - t_buy > 30:       # 30 分钟没成交撤单，换下一时刻
                break
        if fill < 0:
            i += 60 if fill < 0 and i + 60 < n else 1
            continue
        sell_px = ap0[fill] * (1.0 + sell_bp * 1e-4)
        t_sell = hm[fill]
        # ---- 等卖单成交 / 超时 ----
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
    hold_min = kw.get('hold_min', 10)
    stop_bp = kw.get('stop_bp', 15.0)
    min_spread_bp = kw.get('min_spread_bp', 8.0)
    max_rounds = kw.get('max_rounds', 12)
    vol_cap_bp = kw.get('vol_cap_bp', 0.0)
    nets, days = [], set()
    rounds_day = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        r = sim_day(g, depth_bp, sell_bp, hold_min, stop_bp, min_spread_bp,
                    max_rounds, vol_cap_bp)
        if r:
            days.add(day)
            rounds_day.append(len(r))
            nets.extend([x[0] for x in r])
    if not nets:
        print('%-26s 无成交' % name)
        return None
    nets = np.array(nets)
    n = len(nets)
    mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    rpd = n / float(len(days))
    print('%-26s 轮数 %5d  日均 %5.1f  单轮 %+6.2fbp  t=%+5.2f  胜率 %4.1f%%  中位 %+5.1fbp'
          % (name, n, rpd, mu, t, (nets > 0).mean() * 100, np.median(nets)))
    return mu, rpd


if __name__ == '__main__':
    df = load()
    print('tick %d 条，%d 只，%d 个交易日' % (len(df), df['sym'].nunique(), df['date'].nunique()))
    cfgs = [
        ('C0 现网：买一/卖一 8bp门槛', dict(depth_bp=0, sell_bp=0, min_spread_bp=8)),
        ('C1 挂深 5bp / 卖一', dict(depth_bp=5, sell_bp=0, min_spread_bp=8)),
        ('C2 挂深 10bp / 卖一', dict(depth_bp=10, sell_bp=0, min_spread_bp=8)),
        ('C3 挂深 5bp / 卖一+5bp', dict(depth_bp=5, sell_bp=5, min_spread_bp=10)),
        ('C4 挂深 10bp / 卖一+10bp', dict(depth_bp=10, sell_bp=10, min_spread_bp=15)),
        ('C5 买一 / 门槛 15bp', dict(depth_bp=0, sell_bp=0, min_spread_bp=15)),
        ('C6 买一 / 门槛 25bp', dict(depth_bp=0, sell_bp=0, min_spread_bp=25)),
        ('C7 买一 / 跳过高波动', dict(depth_bp=0, sell_bp=0, min_spread_bp=8, vol_cap_bp=8)),
        ('C8 挂深5 / 门槛15 / 低波8', dict(depth_bp=5, sell_bp=0, min_spread_bp=15, vol_cap_bp=8)),
        ('C9 挂深10 / 门槛15 / 持5分', dict(depth_bp=10, sell_bp=0, min_spread_bp=15, hold_min=5)),
        ('C10 挂深15 / 门槛20 / 持5分', dict(depth_bp=15, sell_bp=0, min_spread_bp=20, hold_min=5)),
    ]
    for name, kw in cfgs:
        run(df, name, **kw)
