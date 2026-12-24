# coding=utf-8
"""v67：TradingView 高赞策略部件对 01 卫星腿的增量检验。

在 01 v23.2 卫星腿的日度权重路径上叠加热门策略的“退出/过滤”部件，
不改选标、不改核心、不改生产参数。所有信号只用前一日收盘，
权重在次日开盘生效，单边成本 0.12%。证据等级 B，探索性。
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
import lab_v66_tv_top10 as TV
from backtest_evidence import load_close_panel, load_open_panel
from backtest_v10 import run2
from backtest_v26 import blend_multi
from backtest_v37 import stats
from lab_v65_01_execution_price import core_weights, next_open_returns

OUT = os.path.join(HERE, 'research_v67_tv_components.json')
BOND = S.BOND
COST = S.COST


def load_ohlc_need(need, cutoff):
    close = load_close_panel(need, cutoff=cutoff)
    open_ = load_open_panel(need, close.index)
    high, low = {}, {}
    for sym in need:
        path = os.path.join(HERE, 'data', sym.replace('.', '_') + '.csv')
        df = pd.read_csv(path, parse_dates=['eob']).set_index('eob').sort_index().loc[:cutoff]
        high[sym] = df['high']
        low[sym] = df['low']
    return close, open_, pd.concat(high, axis=1).reindex(close.index), pd.concat(low, axis=1).reindex(close.index)


def weights_cost(w):
    return (w - w.shift(1).fillna(0.0)).abs().sum(axis=1) * COST


def apply_keep(base_w, keep, eq_cols):
    """把信号为 False 的卫星权重并入国债，保留核心与其余仓位。"""
    w = base_w.copy()
    for col in eq_cols:
        if col not in w.columns:
            continue
        k = keep[col].reindex(w.index).fillna(False).astype(bool)
        cut = w[col].where(~k, 0.0)
        if BOND not in w.columns:
            w[BOND] = 0.0
        w[BOND] = w[BOND] + cut
        w[col] = w[col].where(k, 0.0)
    return w


def trailing_keep(base_w, close, atr_df, mult, eq_cols):
    """从持仓期高点回撤超过 mult×ATR 即退出，回到债券；基线清仓后才重新武装。"""
    keep = pd.DataFrame(False, index=base_w.index, columns=eq_cols)
    peak, stopped = {}, {}
    idx = base_w.index
    for t in range(1, len(idx)):
        pc = close.iloc[t - 1]
        for col in eq_cols:
            target = float(base_w.iloc[t].get(col, 0.0)) > 1e-12
            if not target:
                peak.pop(col, None)
                stopped.pop(col, None)
                continue
            if stopped.get(col, False):
                continue
            px = pc.get(col, np.nan)
            a = atr_df.iloc[t - 1].get(col, np.nan)
            if pd.isna(px):
                continue
            pk = max(peak.get(col, float(px)), float(px))
            peak[col] = pk
            if pd.notna(a) and float(px) < pk - mult * float(a):
                stopped[col] = True
                continue
            keep.iloc[t, keep.columns.get_loc(col)] = True
    return keep


def evaluate(name, w, close, open_, idx_start, idx_end):
    cost = weights_cost(w)
    sat = next_open_returns(close, open_, w, cost).loc[idx_start:idx_end]
    st = stats(sat)
    turn = float((w.loc[idx_start:idx_end].diff().abs().sum(axis=1).sum() * 252.0 / len(sat)))
    expo = float(w.reindex(sat.index)[list(S.UNIVERSE)].sum(axis=1).mean())
    return {
        'name': name, 'cagr': st['cagr'], 'mdd': st['mdd'], 'sharpe': st['sharpe'],
        'calmar': st['cagr'] / abs(st['mdd']) if st['mdd'] else float('nan'),
        'turnover_year': turn, 'avg_equity': expo, '_sat': sat,
    }


def _path_metrics(arr):
    eq = np.cumprod(1.0 + arr)
    cagr = float(eq[-1] ** (252.0 / len(arr)) - 1.0)
    mdd = float((eq / np.maximum.accumulate(eq) - 1.0).min())
    sharpe = float(arr.mean() / arr.std() * np.sqrt(252.0)) if arr.std() > 0 else float('nan')
    return cagr, mdd, sharpe


def block_bootstrap_delta(base, cand, n_boot=1000, block=20, seed=20261224):
    """对日收益做移动块重抽样，看候选相对基线的增量是否依赖少数几天。"""
    a = np.asarray(base, dtype=float)
    b = np.asarray(cand, dtype=float)
    n = len(a)
    rng = np.random.RandomState(seed)
    nblocks = int(np.ceil(n / float(block)))
    hi = max(1, n - block)
    rows = []
    for _ in range(n_boot):
        starts = rng.randint(0, hi, size=nblocks)
        idx = np.concatenate([np.arange(s, s + block) for s in starts])[:n]
        ca, ma, sa = _path_metrics(a[idx])
        cb, mb, sb = _path_metrics(b[idx])
        rows.append((cb - ca, mb - ma, sb - sa))
    r = np.asarray(rows)
    out = {}
    for j, name in enumerate(('delta_cagr', 'delta_mdd', 'delta_sharpe')):
        x = r[:, j]
        out[name] = {
            'mean': float(x.mean()),
            'p05': float(np.percentile(x, 5)),
            'p50': float(np.percentile(x, 50)),
            'p95': float(np.percentile(x, 95)),
            'prob_gt0': float((x > 0).mean()),
        }
    return out


def main():
    need = list(S.UNIVERSE) + [S.RISK, S.BOND, S.GOLD, S.BENCH]
    close, open_, high, low = load_ohlc_need(need, S.RESEARCH_END)
    params = S.sat_params('01进攻')
    base = run2(close, list(S.UNIVERSE), **params, return_path=True)
    base_w = base['_w'].reindex(close.index).fillna(0.0)
    eq_cols = [c for c in S.UNIVERSE if c in base_w.columns]
    idx = base_w.index
    # 所有部件需 210 日预热；从基线权重路径起点后第 211 个交易日起算，
# 尚未上市的 ETF 由基线权重天然排除，不强制截到 10 只全部上市。
    start = idx[210]
    end = idx[-1]

    base_cost = weights_cost(base_w)
    base_check = (base_cost.reindex(idx).fillna(0.0) - base['_cost'].reindex(idx).fillna(0.0)).abs().max()

    px = close[eq_cols]
    hi = high[eq_cols]
    lo = low[eq_cols]
    atr14 = TV.atr(hi, lo, px, 14)
    atr10 = TV.atr(hi, lo, px, 10)

    h = TV.hma(px, 55)
    sig = {
        'HMA55斜率': h > h.shift(2),
        'EMA10>20': TV.ema(px, 10) > TV.ema(px, 20),
        'GoldenCross50/200': TV.sma(px, 50) > TV.sma(px, 200),
        'SuperTrend10x3': TV.supertrend_long(px, hi, lo, 10, 3.0),
        'PMax走廊': TV.pmax_long(px, hi, lo, 20, 3.0),
    }
    variants = []
    variants.append(evaluate('baseline', base_w, close, open_, start, end))

    # 过滤型部件：信号滞后一日后作用于次日开盘权重
    for name, s in sig.items():
        keep = s.shift(1).reindex(idx).fillna(False)
        w = apply_keep(base_w, keep, eq_cols)
        variants.append(evaluate(name, w, close, open_, start, end))

    # ATR 移动止损：k=2/3/4
    for k in (2.0, 3.0, 4.0):
        keep = trailing_keep(base_w, close, atr14, k, eq_cols)
        w = apply_keep(base_w, keep, eq_cols)
        variants.append(evaluate('ATR14移动止损x%.0f' % k, w, close, open_, start, end))

    # 账户层：01 核心 20% + 卫星 80%
    w_core, c_core = core_weights(close, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    core_open = next_open_returns(close, open_, w_core, c_core).loc[start:end]

    def with_account(v):
        sat = v['_sat']
        ss = stats(sat.loc['2023-01-01':])
        acct = blend_multi([core_open, sat.reindex(core_open.index)], [0.20, 0.80], 0.0012)
        a = stats(acct)
        a23 = stats(acct.loc['2023-01-01':])
        v['acct_cagr'] = a['cagr']
        v['acct_mdd'] = a['mdd']
        v['acct_sharpe'] = a['sharpe']
        v['acct_calmar'] = a['cagr'] / abs(a['mdd']) if a['mdd'] else float('nan')
        v['sat_2023_cagr'] = ss['cagr']
        v['sat_2023_mdd'] = ss['mdd']
        v['sat_2023_calmar'] = ss['cagr'] / abs(ss['mdd']) if ss['mdd'] else float('nan')
        v['since_2023'] = {'cagr': a23['cagr'], 'mdd': a23['mdd'], 'sharpe': a23['sharpe'],
                           'calmar': a23['cagr'] / abs(a23['mdd']) if a23['mdd'] else float('nan')}
        v['_acct'] = acct
        del v['_sat']
        return v

    for v in variants:
        with_account(v)

    # PMax 参数平台检验：EMA 长度 × ATR 乘数，固定 ATR10
    grid = []
    for n in (10, 20, 30, 40):
        for mult in (2.0, 2.5, 3.0, 4.0):
            s = TV.pmax_long(px, hi, lo, n=n, mult=mult, atr_n=10)
            keep = s.shift(1).reindex(idx).fillna(False)
            w = apply_keep(base_w, keep, eq_cols)
            v = evaluate('PMax(EMA%d,ATR10x%.1f)' % (n, mult), w, close, open_, start, end)
            grid.append(with_account(v))

    def keep_fields(v):
        return {k: (float(x) if isinstance(x, (np.floating, float)) else x)
                for k, x in v.items() if not k.startswith('_')}

    res = {
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'cutoff': S.RESEARCH_END,
        'sample': {'start': start.strftime('%Y-%m-%d'), 'end': end.strftime('%Y-%m-%d'),
                   'n_days': int(len(core_open))},
        'cost_one_way': COST,
        'baseline_cost_check_max_abs_diff': float(base_check),
        'variants': [keep_fields(v) for v in variants],
        'pmax_grid': [keep_fields(v) for v in grid],
    }
    b0 = variants[0]
    res['pmax_grid_summary'] = {
        'n_variants': len(grid),
        'beat_baseline_sat_calmar': sum(1 for v in grid if v['calmar'] > b0['calmar']),
        'beat_baseline_2023_calmar': sum(1 for v in grid if v['since_2023']['calmar'] > b0['since_2023']['calmar']),
        'beat_baseline_both': sum(1 for v in grid if v['calmar'] > b0['calmar'] and v['since_2023']['calmar'] > b0['since_2023']['calmar']),
        'max_sat_calmar': max(v['calmar'] for v in grid),
        'min_sat_calmar': min(v['calmar'] for v in grid),
    }
    pmax_v = next(v for v in variants if v['name'] == 'PMax走廊')
    res['bootstrap_pmax_vs_baseline'] = block_bootstrap_delta(
        variants[0]['_acct'].values, pmax_v['_acct'].values)
    with io.open(OUT, 'w', encoding='utf-8', newline='') as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)

    print('01 satellite overlay test | %s ~ %s | n=%d | base cost diff %.2e' % (
        res['sample']['start'], res['sample']['end'], res['sample']['n_days'], base_check))
    print('%-20s %8s %8s %8s %8s %8s %8s | %8s %8s %8s' % (
        'variant', 'satCAGR', 'satMDD', 'satShp', 'satCal', 'turn/yr', 'equity', 'acctCAGR', 'acctMDD', '23+Cal'))
    for v in variants:
        print('%-20s %7.2f%% %7.2f%% %8.2f %8.2f %8.2f %8.2f | %7.2f%% %7.2f%% %8.2f' % (
            v['name'], v['cagr'] * 100, v['mdd'] * 100, v['sharpe'], v['calmar'],
            v['turnover_year'], v['avg_equity'], v['acct_cagr'] * 100, v['acct_mdd'] * 100,
            v['since_2023']['calmar']))
    s = res['pmax_grid_summary']
    print('PMax grid %d variants: beat full sat Calmar %d, beat 2023+ Calmar %d, beat both %d; Calmar range %.2f-%.2f' % (
        s['n_variants'], s['beat_baseline_sat_calmar'], s['beat_baseline_2023_calmar'],
        s['beat_baseline_both'], s['min_sat_calmar'], s['max_sat_calmar']))
    top = sorted(grid, key=lambda v: v['since_2023']['calmar'], reverse=True)[:5]
    for v in top:
        print('  %-24s satCal %.2f 2023+Cal %.2f acctCAGR %.2f%%' % (
            v['name'], v['calmar'], v['since_2023']['calmar'], v['acct_cagr'] * 100))
    bs = res['bootstrap_pmax_vs_baseline']
    print('bootstrap PMax vs baseline (account, block=20): dCAGR %.2f%% p05 %.2f%% p95 %.2f%% P(>0)=%.2f | dSharpe %.2f P(>0)=%.2f | dMDD %.2f%% P(>0)=%.2f' % (
        bs['delta_cagr']['mean'] * 100, bs['delta_cagr']['p05'] * 100, bs['delta_cagr']['p95'] * 100, bs['delta_cagr']['prob_gt0'],
        bs['delta_sharpe']['mean'], bs['delta_sharpe']['prob_gt0'],
        bs['delta_mdd']['mean'] * 100, bs['delta_mdd']['prob_gt0']))
    print('OUT', OUT)


if __name__ == '__main__':
    main()