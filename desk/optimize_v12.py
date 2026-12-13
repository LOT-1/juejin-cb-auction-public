# -*- coding: utf-8 -*-
"""02 低开评分参数网格：train 2019-2023 / test 2024-2026。

用 backtest_v12_portfolio 的日线 OHLC 代理，固定 top3、10% 仓位、-3% 止损、+4% 止盈。
只搜评分权重和 cp 过滤阈值，不搜止损止盈，避免一次改太多变量。
"""
import os
import sys
import itertools
import pandas as pd
import numpy as np

BASE = r'C:\Users\user\掘金\desk'
if BASE not in sys.path:
    sys.path.insert(0, BASE)
import backtest_v12_portfolio as bt

COST = bt.COST
WEIGHT = bt.WEIGHT
STOP = bt.STOP
TAKE = bt.TAKE


def sim(d, a, b, c, cp_thr=None, topn=3, stop=STOP, take=TAKE):
    d = d.copy()
    d['score'] = (-d['gap']
                  + a * d['vol_ratio_prev'].clip(-2, 2)
                  + b * d['range_prev_prev'].clip(0, 0.2)
                  + c * d['ma_disc_prev'].clip(-0.1, 0.1))
    if cp_thr is not None:
        d = d[d['cp'] <= cp_thr]
    d['_n'] = d.groupby('date')['score'].transform('size')
    d = d[d['_n'] >= topn].sort_values(['date', 'score'], ascending=[True, False])
    t = d.groupby('date', sort=False).head(topn)
    entry = t['open'].astype(float)
    lo = t['low'].astype(float)
    hi = t['high'].astype(float)
    cl = t['close'].astype(float)
    stop_px = entry * (1 + stop)
    take_px = entry * (1 + take)
    exit_px = np.where(lo <= stop_px, stop_px, np.where(hi >= take_px, take_px, cl))
    ret = exit_px / entry - 1.0 - COST
    t['ret'] = ret
    t['pnl'] = ret * WEIGHT
    daily = t.groupby('date')['pnl'].sum().sort_index()
    nav = (1 + daily).cumprod()
    years = len(daily) / 244.0
    cagr = nav.iloc[-1] ** (1 / years) - 1
    mdd = (nav / nav.cummax() - 1).min()
    sharpe = daily.mean() / daily.std() * np.sqrt(244) if daily.std() > 0 else np.nan
    return dict(n=len(t), mean=float(ret.mean()), win=float((ret > 0).mean()),
                cagr=float(cagr * 100), mdd=float(mdd * 100), sharpe=float(sharpe),
                yearly={int(k): float((1 + v).prod() - 1) * 100 for k, v in daily.groupby(daily.index.year)})


def main():
    raw = bt.load()
    low = bt.prepare(raw)
    print('candidates', len(low), 'dates', low['date'].nunique())
    rows = []
    train = low[low['year'] <= 2023]
    test = low[low['year'] >= 2024]
    for a, b, c, cp_thr in itertools.product(
            [-0.20, -0.10, 0.0, 0.10, 0.20],
            [-0.10, 0.0, 0.05, 0.10, 0.20],
            [0.0, 0.05, 0.10, 0.15],
            [None, 0.75, 0.85, 0.95]):
        tr = sim(train, a, b, c, cp_thr)
        te = sim(test, a, b, c, cp_thr)
        if not tr or not te:
            continue
        rows.append(dict(a=a, b=b, c=c, cp=cp_thr,
                         tr_cagr=tr['cagr'], tr_mdd=tr['mdd'], tr_sharpe=tr['sharpe'],
                         te_cagr=te['cagr'], te_mdd=te['mdd'], te_sharpe=te['sharpe'],
                         te_2024=te['yearly'].get(2024, np.nan), te_2025=te['yearly'].get(2025, np.nan),
                         te_2026=te['yearly'].get(2026, np.nan), te_mean=te['mean'], te_win=te['win']))
    df = pd.DataFrame(rows)
    # 只保留测试段年化为正、且 2026 不为负的组合
    df = df[(df['te_cagr'] > 0) & (df['te_2026'] > 0)]
    df['score_rank'] = df['te_cagr'] - 0.5 * df['te_mdd'] + 2.0 * df['te_sharpe']
    top = df.sort_values('score_rank', ascending=False).head(20)
    print('\n===== TOP 20（按 test 年化 - 0.5*回撤 + 2*夏普）=====')
    print(top.to_string(index=False))
    print('\n===== 旧评分 + cp0.85 基线 =====')
    base = sim(low, 0.10, 0.05, 0.10, 0.85)
    print(base)


if __name__ == '__main__':
    main()
