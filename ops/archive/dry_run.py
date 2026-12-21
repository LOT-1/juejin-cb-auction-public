# -*- coding: utf-8 -*-
"""信号预演：不依赖策略进程，独立算一遍两个策略当前的选股结果"""
import numpy as np
from gm.api import *

set_token("REDACTED_EMGM_TOKEN")

MOM_POOL = [
    'SHSE.600519', 'SHSE.601318', 'SHSE.600036', 'SZSE.000858',
    'SHSE.601899', 'SHSE.600276', 'SZSE.300750', 'SZSE.002594',
    'SHSE.601012', 'SHSE.600030', 'SZSE.000001', 'SHSE.600887',
    'SHSE.601888', 'SZSE.002415', 'SHSE.600900', 'SHSE.601166',
]
REV_POOL = [
    'SHSE.600009', 'SHSE.600031', 'SHSE.600048', 'SHSE.600104',
    'SHSE.600196', 'SHSE.600309', 'SHSE.600438', 'SHSE.600585',
    'SHSE.601088', 'SHSE.601211', 'SHSE.601601', 'SHSE.601668',
    'SZSE.000002', 'SZSE.000063', 'SZSE.000333', 'SZSE.000651',
    'SZSE.002027', 'SZSE.002142', 'SZSE.300059', 'SZSE.300124',
]


def closes(symbol, end, n):
    bars = history_n(symbol=symbol, frequency='1d', count=n, end_time=end,
                     fields='close', adjust=ADJUST_PREV, fill_missing='Last', df=True)
    if bars is None or len(bars) < n:
        return None
    return bars['close'].values.astype(float)


def main():
    last = get_previous_n_trading_dates(exchange='SHSE', date='2026-12-03', n=1)[0]
    print('基准交易日:', last)

    print('\n【动量轮动 **ST】20 日动量，需站上 60 日均线')
    scores = []
    for s in MOM_POOL:
        c = closes(s, last, 61)
        if c is None:
            print('  数据不足', s)
            continue
        ma60 = c[-60:].mean()
        mom = c[-1] / c[-21] - 1
        ok = c[-1] > ma60
        scores.append((s, mom, ok))
        print('  {:12s} 收盘{:9.2f} MA60{:9.2f} 20日动量{:7.2%} {}'.format(s, c[-1], ma60, mom, '✓' if ok else '×'))
    picks = sorted([x for x in scores if x[2]], key=lambda x: x[1], reverse=True)[:3]
    print('  → 目标持仓:', [p[0] for p in picks])

    print('\n【超跌反弹 ***ST】20 日 z 分数，z<=-1.5 才买')
    zs = []
    for s in REV_POOL:
        c = closes(s, last, 20)
        if c is None:
            print('  数据不足', s)
            continue
        z = (c[-1] - c.mean()) / c.std() if c.std() > 0 else 0
        zs.append((s, z, c[-1]))
    zs.sort(key=lambda x: x[1])
    for s, z, px in zs[:6]:
        print('  {:12s} 收盘{:9.2f} z={:6.2f}'.format(s, px, z))
    print('  → 超跌候选:', [s for s, z, _ in zs if z <= -1.5][:3] or '暂无（等周三再算）')


if __name__ == '__main__':
    main()
