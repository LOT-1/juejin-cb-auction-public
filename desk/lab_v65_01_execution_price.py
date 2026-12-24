# coding=utf-8
"""v65：01 多资产核心–卫星的成交时点敏感性。

同一组周频信号、权重、止损与过热规则，只改变成交假设：
1. close_next：沿用 run2 现有口径，信号日收盘即换仓，收益按收盘到收盘计；
2. next_open：信号次日开盘换仓，旧仓吃隔夜缺口，新仓只吃开盘到收盘；
3. next_close：信号次日收盘才换仓，旧仓吃完整一天，新仓从再下一日开始。

三组共用同一套日线权重路径和成本记录，差别只在执行日的隔夜段归属。
日线开盘价是近似，不含盘口排队与冲击成本。
"""
from __future__ import print_function

import io
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import strategy_v51 as S
from backtest_evidence import load_close_panel, load_open_panel
from backtest_v10 import run2
from backtest_v26 import blend_multi
from backtest_v37 import stats

OUT = os.path.join(HERE, 'research_v65.json')


def core_weights(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA):
    idx = panel.index
    on = pd.Series(1.0, index=idx)
    if risk_ma:
        on = (panel[S.RISK] > panel[S.RISK].rolling(risk_ma).mean()).astype(float).shift(1).fillna(0)
    g = (panel[S.GOLD] > panel[S.GOLD].rolling(gold_ma).mean()).astype(float).shift(1).fillna(0)
    w = pd.DataFrame(index=idx)
    w[S.RISK] = parts[0] * on
    w[S.GOLD] = parts[2] * g
    w[S.BOND] = 1.0 - w[S.RISK] - w[S.GOLD]
    cost = pd.Series(0.0, index=idx)
    if risk_ma:
        cost += (on.diff().abs() > 0.5).astype(float) * parts[0] * S.COST
    if parts[2] > 0:
        cost += (g.diff().abs() > 0.5).astype(float) * parts[2] * S.COST
    return w, cost.fillna(0.0)


def next_open_returns(close, open_, weights, cost):
    idx = close.index
    cols = list(weights.columns)
    cc = close[cols].pct_change()
    ov = open_[cols] / close[cols].shift(1) - 1.0
    intra = close[cols] / open_[cols] - 1.0
    wmat = weights.reindex(index=idx, columns=cols).fillna(0.0)
    cvec = cost.reindex(idx).fillna(0.0)
    out = []
    prev = pd.Series(0.0, index=cols)
    for i, dt in enumerate(idx):
        w = wmat.loc[dt]
        changed = float((w - prev).abs().sum()) > 1e-12
        if i == 0:
            r = float((w * cc.loc[dt].fillna(0.0)).sum())
        elif changed:
            r_ov = float((prev * ov.loc[dt].fillna(0.0)).sum())
            r_id = float((w * intra.loc[dt].fillna(cc.loc[dt]).fillna(0.0)).sum())
            r = r_ov + r_id
        else:
            r = float((w * cc.loc[dt].fillna(0.0)).sum())
        out.append(r - float(cvec.loc[dt]))
        prev = w
    return pd.Series(out, index=idx)


def next_close_returns(close, weights, cost):
    cols = list(weights.columns)
    cc = close[cols].pct_change().fillna(0.0)
    wlag = weights.reindex(columns=cols).fillna(0.0).shift(1).fillna(0.0)
    return (wlag * cc).sum(axis=1) - cost.reindex(close.index).fillna(0.0)


def summarize(acct, sat=None, core=None):
    full = stats(acct)
    sub = stats(acct.loc['2023-01-01':])
    out = {'full': full, 'since_2023': sub}
    if sat is not None:
        out['satellite'] = {'full': stats(sat), 'since_2023': stats(sat.loc['2023-01-01':])}
    if core is not None:
        out['core'] = {'full': stats(core), 'since_2023': stats(core.loc['2023-01-01':])}
    return out


def main():
    need = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]
    close = load_close_panel(need, cutoff=S.RESEARCH_END)
    open_ = load_open_panel(need, close.index)
    sat = run2(close, list(S.UNIVERSE), **S.sat_params('01进攻'), return_path=True)
    core_cur = S.core_ret(close, parts=(0.60, 0.25, 0.15), risk_ma=0,
                          gold_ma=S.GOLD_GATE_MA)
    idx = core_cur.index

    w_core, c_core = core_weights(close)
    core_open = next_open_returns(close, open_, w_core, c_core).loc[idx]
    core_close = next_close_returns(close, w_core, c_core).loc[idx]

    sat_close = sat['_ret'].loc[idx]
    sat_open = next_open_returns(close, open_, sat['_w'], sat['_cost']).loc[idx]
    sat_next_close = next_close_returns(close, sat['_w'], sat['_cost']).loc[idx]

    acct_close = blend_multi([core_cur, sat_close], [0.20, 0.80], 0.0012)
    acct_open = blend_multi([core_open, sat_open], [0.20, 0.80], 0.0012)
    acct_next_close = blend_multi([core_close, sat_next_close], [0.20, 0.80], 0.0012)

    res = {
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'cutoff': S.RESEARCH_END,
        'sample': {
            'start': acct_close.index[0].strftime('%Y-%m-%d'),
            'end': acct_close.index[-1].strftime('%Y-%m-%d'),
            'n_days': int(len(acct_close)),
        },
        'cost_one_way': float(S.COST),
        'blend_cost': 0.0012,
        'core_parts': [0.60, 0.25, 0.15],
        'core_weight': 0.20,
        'close_next': summarize(acct_close, sat_close, core_cur),
        'next_open': summarize(acct_open, sat_open, core_open),
        'next_close': summarize(acct_next_close, sat_next_close, core_close),
    }
    res['delta_next_open_vs_close'] = {
        'account': {k: res['next_open']['full'][k] - res['close_next']['full'][k]
                    for k in ('cagr', 'mdd', 'sharpe')},
        'account_2023': {k: res['next_open']['since_2023'][k] - res['close_next']['since_2023'][k]
                         for k in ('cagr', 'mdd', 'sharpe')},
    }

    with io.open(OUT, 'w', encoding='utf-8', newline='') as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1, default=str)

    print('01 execution price sensitivity | %s ~ %s | n=%d' % (
        res['sample']['start'], res['sample']['end'], res['sample']['n_days']))
    print('%-12s %8s %8s %8s | %8s %8s %8s' % (
        'convention', 'CAGR', 'MDD', 'Sharpe', '23+ CAGR', '23+ MDD', '23+ Sharpe'))
    for key, label in (('close_next', 'close_next'), ('next_open', 'next_open'),
                       ('next_close', 'next_close')):
        full = res[key]['full']
        sub = res[key]['since_2023']
        print('%-12s %7.2f%% %7.2f%% %8.2f | %7.2f%% %7.2f%% %8.2f' % (
            label, full['cagr'] * 100, full['mdd'] * 100, full['sharpe'],
            sub['cagr'] * 100, sub['mdd'] * 100, sub['sharpe']))
    print('delta next_open vs close_next: ' +
          ', '.join('%s %+.2f%%' % (k, v * 100) for k, v in
                    res['delta_next_open_vs_close']['account'].items() if k != 'sharpe') +
          ', sharpe %+.2f' % res['delta_next_open_vs_close']['account']['sharpe'])
    print('OUT', OUT)


if __name__ == '__main__':
    main()