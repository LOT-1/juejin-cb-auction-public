# -*- coding: utf-8 -*-
"""02 v13.0 单方案复核：score = -gap - 0.10*range，cp<=0.95。"""
import sys
BASE = r'C:\Users\user\掘金\desk'
if BASE not in sys.path:
    sys.path.insert(0, BASE)
import backtest_v12_portfolio as bt
import optimize_v12 as op


def show(label, d, a=0.0, b=-0.10, c=0.0, cp=0.95):
    s = op.sim(d, a, b, c, cp)
    print(label)
    print('  n=%d mean=%+.5f win=%.2f%% cagr=%.2f%% mdd=%.2f%% sharpe=%.2f' %
          (s['n'], s['mean'], s['win'] * 100, s['cagr'], s['mdd'], s['sharpe']))
    print('  yearly', {k: round(v, 2) for k, v in s['yearly'].items()})


def main():
    low = bt.prepare(bt.load())
    show('FULL 2019-2026', low)
    show('TRAIN 2019-2023', low[low['year'] <= 2023])
    show('TEST 2024-2026', low[low['year'] >= 2024])
    show('FULL no-cp', low, cp=None)
    show('TEST no-cp', low[low['year'] >= 2024], cp=None)


if __name__ == '__main__':
    main()
