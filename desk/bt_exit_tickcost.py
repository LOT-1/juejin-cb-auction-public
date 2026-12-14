# coding=utf-8
"""Z11：出场时点的真实盘口成本（3 秒五档）

回测里进出各扣 8bp 滑点，是个常数假设。但 11:25 是上午收盘前，价差可能更宽。
这里用 5 日 3 秒盘口直接量：如果要卖 18% 仓位，挂在买一能吃多少、成本几个 bp。
分别看 09:31 / 10:00 / 11:25 / 14:00 的价差与买一厚度。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet'
SLOTS = ['093100', '100000', '112500', '140000']
ORDER_NOTIONAL = 180000.0     # 每只 18% × 100 万


def main():
    df = pd.read_parquet(P)
    print('列：%s' % list(df.columns))
    df['ts'] = pd.to_datetime(df['ts'])
    df['hm'] = df['ts'].dt.strftime('%H%M%S')
    df['mid'] = (df['ap0'] + df['bp0']) / 2.0
    df = df[(df['mid'] > 0) & (df['bp0'] > 0) & (df['ap0'] > 0)].copy()
    df['sp_bp'] = (df['ap0'] - df['bp0']) / df['mid'] * 1e4
    df['bid_notional'] = df['bv0'] * df['bp0'] * 10.0   # 转债 1 手 = 10 张，面值 100

    print('\n取最接近各时点的快照（±30 秒内）')
    print('%-9s %8s %10s %12s %12s %10s' %
          ('时点', '样本', '中位价差', '买一金额中位', '要吃穿的比例', '冲击bp'))
    for slot in SLOTS:
        hh, mm, ss = int(slot[:2]), int(slot[2:4]), int(slot[4:])
        target = hh * 3600 + mm * 60 + ss
        rows = []
        for d, g in df.groupby(df['ts'].dt.date):
            sec = g['ts'].dt.hour * 3600 + g['ts'].dt.minute * 60 + g['ts'].dt.second
            m = (sec - target).abs() <= 30
            if m.any():
                sub = g[m].sort_values('ts').groupby('sym').last()
                rows.append(sub)
        if not rows:
            continue
        s = pd.concat(rows)
        cover = (s['bid_notional'] / ORDER_NOTIONAL).values
        # 吃穿买一后每一档更深，这里只给"买一被吃掉的概率"，作为冲击成本下界代理
        print('%-9s %8d %9.2fbp %12s %11.1f%% %9s'
              % ('%s:%s' % (slot[:2], slot[2:4]), len(s),
                 np.median(s['sp_bp']),
                 '%.0f 万' % (np.median(s['bid_notional']) / 1e4),
                 (cover >= 1).mean() * 100,
                 '0.5×价差'))

    print('\n按"卖 18 万"估算的真实单边成本（吃买一，不足再吃买二均价近似）：')
    for slot in SLOTS:
        hh, mm, ss = int(slot[:2]), int(slot[2:4]), int(slot[4:])
        target = hh * 3600 + mm * 60 + ss
        costs = []
        for d, g in df.groupby(df['ts'].dt.date):
            sec = g['ts'].dt.hour * 3600 + g['ts'].dt.minute * 60 + g['ts'].dt.second
            m = (sec - target).abs() <= 30
            if not m.any():
                continue
            sub = g[m].sort_values('ts').groupby('sym').last()
            # 全部按"卖在买一价"算，等于付半个价差
            costs.append(((sub['mid'] - sub['bp0']) / sub['mid'] * 1e4).values)
        if costs:
            c = np.concatenate(costs)
            print('  %s:%s  中位 %.2fbp  p90 %.2fbp  均值 %.2fbp'
                  % (slot[:2], slot[2:4], np.median(c), np.percentile(c, 90), c.mean()))


if __name__ == '__main__':
    main()