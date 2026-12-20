# -*- coding: utf-8 -*-
"""v22.2 证据脚本：按生产 _entry_s4 代理口径复核 01 旧引擎 S4 的期望。

口径（来自旧 01 main._entry_s4 与 09:55 隔日兑现）：
- 昨日盘中触及涨停价但收盘未封住（炸板）
- 今日涨幅 0.5%~4.0%，最低价不破昨收 -2%，成交额 >= 5e7
- 代理成交：今日收盘买入，次日开盘卖出；往返成本 16bp
- 对照：买入后持有 1/2/3/4/5 个交易日收盘；今日开盘买→次日开盘卖
输出 research/v22/bt01_s4_falsify.json，供报告与私有库复核。
"""
from __future__ import print_function

import io
import json
import os

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

PANEL = r"C:\Users\user\quant_data\strategy_upgrade\hf\panel_01.parquet"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   'research', 'v22', 'bt01_s4_falsify.json')
COST = 0.0016


def summarize(net, dates):
    net = pd.Series(net).dropna()
    n = int(len(net))
    if n < 2:
        return {'n': n}
    t_trade = float(net.mean() / (net.std(ddof=1) / np.sqrt(n)))
    daily = pd.DataFrame({'d': dates.reindex(net.index), 'r': net}).groupby('d')['r'].agg(['count', 'mean'])
    t_daily = float(daily['mean'].mean() / (daily['mean'].std(ddof=1) / np.sqrt(len(daily))))
    return {
        'n': n, 'mean_pct': round(float(net.mean() * 100), 4),
        'median_pct': round(float(net.median() * 100), 4),
        'win_rate_pct': round(float((net > 0).mean() * 100), 1),
        't_trade': round(t_trade, 2), 't_daily_cluster': round(t_daily, 2),
        'days': int(len(daily)),
    }


def main():
    cols = ['symbol', 'date', 'open', 'high', 'low', 'close', 'pc', 'ret', 'lim_px',
            'zt', 'amount', 'n_open', 'n_close']
    df = pq.read_table(PANEL, columns=cols).to_pandas()
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values(['symbol', 'date']).reset_index(drop=True)
    g = df.groupby('symbol')
    prev_high = g['high'].shift(1)
    prev_lim = g['lim_px'].shift(1)
    prev_zt = g['zt'].shift(1)
    blast = ((prev_high >= prev_lim - 1e-6) & (prev_zt == False)).fillna(False)
    today = ((df['ret'] >= 0.005) & (df['ret'] <= 0.04) &
             (df['low'] >= df['pc'] * 0.98) & (df['amount'] >= 5e7))
    mask = today & blast & df['n_open'].notna() & (df['close'] > 0)

    res = {'panel': os.path.basename(PANEL), 'cost_bp': 16,
           'rule': 'prev_touch_limit_not_sealed; ret 0.5%~4%; low>=pc*0.98; amount>=5e7',
           'rows': int(len(df))}
    buy_close = df['close']
    res['close_to_next_open'] = summarize((df['n_open'] / buy_close - 1.0 - COST)[mask], df['date'])
    res['close_to_next_close'] = summarize((df['n_close'] / buy_close - 1.0 - COST)[mask], df['date'])
    res['open_to_next_open_control'] = summarize((df['n_open'] / df['open'] - 1.0 - COST)[mask], df['date'])
    horizons = {}
    for k in [1, 2, 3, 4, 5]:
        fwd = g['close'].shift(-k)
        horizons['%dd' % k] = summarize((fwd / buy_close - 1.0 - COST)[mask], df['date'])
    res['close_to_close_horizons'] = horizons
    yearly = {}
    for y, idx in df.loc[mask].groupby(df.loc[mask, 'date'].dt.year).groups.items():
        sub = df.loc[idx]
        yearly[str(int(y))] = summarize(sub['n_open'] / sub['close'] - 1.0 - COST, sub['date'])
    res['yearly_close_to_next_open'] = yearly
    # 2026 单独看 3 日持有
    idx26 = df.loc[mask & (df['date'].dt.year == 2026)].index
    res['2026_close_to_3d_close'] = summarize(
        (g['close'].shift(-3) / buy_close - 1.0 - COST).reindex(idx26), df.loc[idx26, 'date'])

    d = os.path.dirname(OUT)
    if not os.path.isdir(d):
        os.makedirs(d)
    with io.open(OUT, 'w', encoding='utf-8') as f:
        f.write(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()