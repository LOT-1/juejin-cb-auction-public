# coding=utf-8
"""转债做市 · 盘口失衡（I 段）：从"看价差"进到"看买卖压强"

前面 A~H 段试的全是价格维度：价差多宽、抬几个 tick、持多久、跌多少不买。
全部结论都指向同一件事——单轮期望由逆向选择决定，价格类过滤器救不回来。

这一段换维度：不看价格，看**挂单量**。
最优档买卖量失衡 OBI = (bv0 - av0) / (bv0 + av0)：
  OBI > 0 买盘厚，价格更容易往上跳，我们买进来之后卖一更容易被吃掉；
  OBI < 0 卖盘厚，接的是往下砸的货。
这是市场微观结构里最稳的一类信号（Cont-Kukanov-Stoikov 2014：订单流失衡与价格变动近似线性）。

同时测一个"聪明出场"：持仓期间 OBI 翻负就先跑，不等 90 秒超时。
账本里 17 轮"超时"平均 -11.76bp、胜率 12%，如果能提前 20 秒跑掉就是纯赚。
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
    df['obi'] = (df['bv0'] - df['av0']) / (df['bv0'] + df['av0']).replace(0, np.nan)
    df['obi'] = df['obi'].fillna(0.0)
    return df.sort_values(['sym', 'ts']).reset_index(drop=True)


def sim_day(g, lift_tick=3, hold_sec=90, stop_bp=35.0, min_spread_bp=8.0,
            max_spread_bp=15.0, max_rounds=30, wait_sec=60,
            obi_min=-9.9, obi_max=9.9, obi_exit=-9.9, vol_cap=0.0):
    px = g['px'].values
    bp0 = g['bp0'].values
    ap0 = g['ap0'].values
    obi = g['obi'].values
    hm = g['hm'].values.astype(float)
    n = len(bp0)
    out = []
    i = 0
    while i < n and len(out) < max_rounds:
        sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
        if sp < min_spread_bp or sp > max_spread_bp:
            i += 1
            continue
        if obi[i] < obi_min or obi[i] > obi_max:
            i += 1
            continue
        if vol_cap > 0 and i >= 20:
            lo = px[i - 20:i + 1].min()
            hi = px[i - 20:i + 1].max()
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
        sell_px = ap0[fill]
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
            if obi_exit > -9.0 and obi[k] <= obi_exit:
                done = k
                exit_px = bp0[k]          # 盘口翻空，按买一主动跑
                break
            if (hm[k] - hm[fill]) * 60.0 >= hold_sec:
                done = k
                exit_px = bp0[k]
                break
        if done < 0:
            break
        net = (exit_px / buy_px - 1.0) * 1e4 - 2.0 * FEE_BP
        out.append((net, (hm[done] - t0) * 60.0))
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
        print('%-42s 无成交' % name)
        return None
    nets = np.array(nets)
    n = len(nets)
    mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    rpd = n / float(len(days))
    print('%-42s 轮数 %5d 日均 %6.1f 单轮 %+7.2fbp t=%+6.2f 中位 %+6.2fbp '
          '胜率 %4.1f%% 均持 %4.0f秒'
          % (name, n, rpd, mu, t, np.median(nets),
             (nets > 0).mean() * 100, np.mean(secs)))
    return mu, rpd, n


if __name__ == '__main__':
    df = load()
    print('tick %d 条，%d 只，%d 日；OBI 中位 %.3f  25%% 分位 %.3f  75%% 分位 %.3f'
          % (len(df), df['sym'].nunique(), df['date'].nunique(),
             df['obi'].median(), df['obi'].quantile(0.25), df['obi'].quantile(0.75)))
    base = dict(lift_tick=3, min_spread_bp=8.0, max_spread_bp=15.0, hold_sec=90)
    cfgs = [
        ('I0 基线 v19.8', dict(base)),
        ('I1 OBI>-0.2（不接重卖压）', dict(base, obi_min=-0.2)),
        ('I2 OBI>0（买盘不弱于卖盘）', dict(base, obi_min=0.0)),
        ('I3 OBI>0.15', dict(base, obi_min=0.15)),
        ('I4 OBI>0.30', dict(base, obi_min=0.30)),
        ('I5 OBI<-0.2（对照组，应该更差）', dict(base, obi_max=-0.2)),
        ('I6 OBI>0 + 波动<60bp', dict(base, obi_min=0.0, vol_cap=60.0)),
        ('I7 OBI>0 + 持仓期 OBI<-0.15 就跑', dict(base, obi_min=0.0, obi_exit=-0.15)),
        ('I8 仅聪明出场（入场不筛）', dict(base, obi_exit=-0.15)),
        ('I9 OBI>0.15 + 聪明出场', dict(base, obi_min=0.15, obi_exit=-0.15)),
        ('I10 OBI>0 + 波动<60 + 聪明出场', dict(base, obi_min=0.0, vol_cap=60.0,
                                             obi_exit=-0.15)),
    ]
    for nm, kw in cfgs:
        run(df, nm, **kw)
    # I5 真正跑一遍"只做卖压重"的对照组
    run(df, 'I5b 只做 OBI<-0.2 的券（对照组）', **dict(base, obi_max=-0.2))