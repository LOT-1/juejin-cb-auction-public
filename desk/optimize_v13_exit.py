# -*- coding: utf-8 -*-
"""v13 评分固定后，测止损/止盈档位。"""
import sys
BASE = r'C:\Users\user\掘金\desk'
if BASE not in sys.path:
    sys.path.insert(0, BASE)
import backtest_v12_portfolio as bt
import optimize_v12 as op


def main():
    low = bt.prepare(bt.load())
    train = low[low['year'] <= 2023]
    test = low[low['year'] >= 2024]
    rows = []
    for stop in [-0.025, -0.030, -0.035, -0.040]:
        for take in [0.035, 0.040, 0.050, 0.060]:
            tr = op.sim(train, 0, -0.10, 0, 0.95, stop=stop, take=take)
            te = op.sim(test, 0, -0.10, 0, 0.95, stop=stop, take=take)
            rows.append((stop, take, tr['cagr'], tr['mdd'], tr['sharpe'],
                         te['cagr'], te['mdd'], te['sharpe'],
                         te['yearly'].get(2024), te['yearly'].get(2025), te['yearly'].get(2026)))
    rows.sort(key=lambda x: -(x[5] - 0.5 * x[6] + 2 * x[7]))
    print('stop take tr_cagr tr_mdd tr_sharpe te_cagr te_mdd te_sharpe 2024 2025 2026')
    for r in rows:
        print('%+.1f%% +%.1f%% %6.2f %6.2f %5.2f %6.2f %6.2f %5.2f %6.1f %6.1f %6.1f' %
              (r[0] * 100, r[1] * 100, r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10]))


if __name__ == '__main__':
    main()
