# coding=utf-8
"""转债做市 · 强制出场到底该不该有（L 段）

K 段的结果把问题指得很清楚：
  77% 的轮次卖一被吃掉，每轮 +2.67bp；
  11.8% 打到 -35bp 止损，实际亏 -42.8bp；
  11.3% 挂满 90 秒没人接，按买一砸出，亏 -13.4bp。
止损放宽到"无"完全没用（-4.40 vs -4.50）——因为真正杀人的不是止损线，是**出场这个动作本身**。

所以这一段问三个问题：
  L1 不做强制平仓，让卖单一直挂着直到成交（收盘按买一结账），期望是多少？
  L2 被止损打出去之后，价格在 60/180/300 秒后回到哪？如果回来，止损就是自己砍自己。
  L3 超时未成交之后，价格在 60/180/300 秒后回到哪？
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
            obi_min=0.0, vol_cap=60.0, sell_give=0, hold_to_fill=False,
            eod_hm=14 * 60 + 50):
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
            if px[k] >= sell_px:
                done, exit_px, why = k, sell_px, 'ask'
                break
            if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                done, exit_px, why = k, bp0[k], 'stop'
                break
            if not hold_to_fill and (hm[k] - hm[fill]) * 60.0 >= hold_sec:
                done, exit_px, why = k, bp0[k], 'timeout'
                break
            if hm[k] >= eod_hm:
                done, exit_px, why = k, bp0[k], 'eod'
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
            nets.extend([x[0] for x in r]); secs.extend([x[1] for x in r])
            whys.extend([x[2] for x in r])
    if not nets:
        print('%-38s 无成交' % name); return
    nets = np.array(nets); n = len(nets)
    mu = nets.mean()
    t = mu / (nets.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    print('%-38s 轮数 %5d 日均 %6.1f 单轮 %+7.2fbp t=%+6.1f 中位 %+6.2f 胜率 %4.1f%% '
          '均持 %4.0f秒' % (name, n, n / float(len(days)), mu, t, np.median(nets),
                          (nets > 0).mean() * 100, np.mean(secs)))
    if show_reason:
        whys = np.array(whys)
        for w in ('ask', 'stop', 'timeout', 'eod'):
            m = whys == w
            if m.sum():
                print('      %-8s %5d 轮 %4.1f%% 均 %+7.2fbp 合计 %+9.1fbp'
                      % (w, m.sum(), m.mean() * 100, nets[m].mean(), nets[m].sum()))


def path_after(df, kind='stop', stop_bp=35.0, hold_sec=90, horizon=300):
    """被止损/超时打出去之后，价格往后走成什么样（相对出场价，bp）"""
    out = {}
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        r = sim_day(g, stop_bp=stop_bp, hold_sec=hold_sec)
        px, bp0, ap0 = g['px'].values, g['bp0'].values, g['ap0'].values
        hm = g['hm'].values.astype(float)
        n = len(bp0)
        # 重新逐轮找 k，这里只按比例抽近似：用"出场价 = 当时买一"反推
        for net, sec, why in r:
            pass
    # 更直接：重新跑一遍，把出场下标带出来
    res = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 200:
            continue
        px, bp0, ap0 = g['px'].values, g['bp0'].values, g['ap0'].values
        obi = g['obi'].values
        hm = g['hm'].values.astype(float)
        n = len(bp0)
        i = 0
        while i < n:
            sp = (ap0[i] - bp0[i]) / bp0[i] * 1e4
            if sp < 8.0 or sp > 15.0 or obi[i] < 0.0:
                i += 1; continue
            if i >= 20:
                lo, hi = px[i - 20:i + 1].min(), px[i - 20:i + 1].max()
                if lo > 0 and (hi - lo) / lo * 1e4 > 60.0:
                    i += 1; continue
            buy_px = bp0[i] + 3 * TICK
            if buy_px >= ap0[i]:
                i += 1; continue
            t0 = hm[i]; fill = -1
            for k in range(i, min(n, i + 1200)):
                if px[k] <= buy_px:
                    fill = k; break
                if hm[k] - t0 > 1.0:
                    break
            if fill < 0:
                i += 1; continue
            sell_px = ap0[fill]; done = -1; why = ''; kk = 0
            for k in range(fill + 1, n):
                if px[k] >= sell_px:
                    done, why, kk = k, 'ask', k; break
                if bp0[k] / buy_px - 1.0 <= -stop_bp * 1e-4:
                    done, why, kk = k, 'stop', k; break
                if (hm[k] - hm[fill]) * 60.0 >= hold_sec:
                    done, why, kk = k, 'timeout', k; break
            if done < 0:
                break
            if why == kind:
                base = bp0[kk]
                row = [why]
                for h in (60, 180, 300):
                    j = kk
                    while j < n and (hm[j] - hm[kk]) * 60.0 < h:
                        j += 1
                    row.append((bp0[j] / base - 1.0) * 1e4 if j < n else np.nan)
                res.append(row)
            i = done + 1
    if not res:
        print('%s 样本 0' % kind); return
    arr = np.array([r[1:] for r in res], dtype=float)
    print('%s 之后价格路径（相对出场买一，bp；正=回来了）：样本 %d' % (kind, len(arr)))
    for j, h in enumerate((60, 180, 300)):
        col = arr[:, j]
        col = col[~np.isnan(col)]
        if len(col):
            print('      +%3d 秒  均值 %+6.1fbp  中位 %+6.1fbp  回到成本以上的比例 %4.1f%%'
                  % (h, col.mean(), np.median(col), (col > 0).mean() * 100))


if __name__ == '__main__':
    df = load()
    print('=== L1 强制出场 vs 持到成交 ===')
    run(df, 'L1a 基准（止损35/超时90）', show_reason=True)
    run(df, 'L1b 止损35 + 持到成交', show_reason=True, hold_to_fill=True)
    run(df, 'L1c 止损80 + 持到成交', show_reason=True, hold_to_fill=True, stop_bp=80.0)
    run(df, 'L1d 止损150 + 持到成交', show_reason=True, hold_to_fill=True, stop_bp=150.0)
    run(df, 'L1e 无止损 + 持到成交', show_reason=True, hold_to_fill=True, stop_bp=1e9)
    run(df, 'L1f 无止损 + 持到成交 + 让1tick', show_reason=True, hold_to_fill=True,
        stop_bp=1e9, sell_give=1)
    run(df, 'L1g 无止损 + 持到成交 + 持120上限', show_reason=True, hold_to_fill=False,
        stop_bp=1e9, hold_sec=120)
    print()
    path_after(df, 'stop')
    print()
    path_after(df, 'timeout')