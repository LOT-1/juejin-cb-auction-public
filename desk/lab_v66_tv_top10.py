# coding=utf-8
"""v66：TradingView 点赞前十策略在 A 股 ETF 上的简化移植检验。

只取有明确规则、可日线复现的七类信号，做多资产等权组合：
信号日收盘生成，次日开盘换仓，单边成本 0.12%，不设做空与杠杆。
每条规则只做多，信号为 1 的品种等权持有，空仓部分收益记 0。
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
from backtest_v37 import stats
from lab_v65_01_execution_price import next_open_returns

OUT = os.path.join(HERE, 'research_v66_tv.json')
WARMUP = 210
COST = S.COST


def rma(s, n):
    return s.ewm(alpha=1.0 / n, adjust=False).mean()


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def sma(s, n):
    return s.rolling(n).mean()


def wma(s, n):
    w = np.arange(1, n + 1, dtype=float)
    return s.rolling(n).apply(lambda x: float(np.dot(x, w) / w.sum()), raw=True)


def hma(s, n):
    half = int(n / 2)
    root = int(np.sqrt(n))
    return wma(2.0 * wma(s, half) - wma(s, n), root)


def rsi(s, n):
    d = s.diff()
    up = rma(d.clip(lower=0.0), n)
    dn = rma((-d).clip(lower=0.0), n)
    rs = up / dn.replace(0.0, np.nan)
    return 100.0 - 100.0 / (1.0 + rs)


def atr(h, l, c, n):
    pc = c.shift(1)
    tr = pd.DataFrame(np.nanmax(np.stack([(h - l).values, (h - pc).abs().values, (l - pc).abs().values]), axis=0),
                      index=c.index, columns=c.columns)
    return rma(tr, n)


def load_ohlc(symbols, cutoff):
    close = load_close_panel(symbols, cutoff=cutoff)
    open_ = load_open_panel(symbols, close.index)
    high, low = {}, {}
    for sym in symbols:
        path = os.path.join(HERE, 'data', sym.replace('.', '_') + '.csv')
        df = pd.read_csv(path, parse_dates=['eob']).set_index('eob').sort_index().loc[:cutoff]
        high[sym] = df['high']
        low[sym] = df['low']
    return close, open_, pd.concat(high, axis=1).reindex(close.index), pd.concat(low, axis=1).reindex(close.index)


def supertrend_long(close, high, low, n=10, mult=3.0):
    atr_ = atr(high, low, close, n)
    hl2 = (high + low) / 2.0
    upper = hl2 + mult * atr_
    lower = hl2 - mult * atr_
    out = {}
    for sym in close.columns:
        c = close[sym].values
        bu = upper[sym].values
        bl = lower[sym].values
        fu = np.full(len(c), np.nan)
        fl = np.full(len(c), np.nan)
        trend = np.zeros(len(c), dtype=int)
        for i in range(len(c)):
            if i == 0 or np.isnan(bu[i]) or np.isnan(bl[i]):
                fu[i] = bu[i]
                fl[i] = bl[i]
                trend[i] = 1 if c[i] > (hl2[sym].iloc[i] if not np.isnan(hl2[sym].iloc[i]) else c[i]) else -1
                continue
            fu[i] = bu[i] if (bu[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
            fl[i] = bl[i] if (bl[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
            if c[i] > fu[i - 1]:
                trend[i] = 1
            elif c[i] < fl[i - 1]:
                trend[i] = -1
            else:
                trend[i] = trend[i - 1]
        out[sym] = pd.Series(trend == 1, index=close.index)
    return pd.DataFrame(out)


def pmax_long(close, high, low, n=20, mult=3.0, atr_n=10):
    ma = ema(close, n)
    atr_ = atr(high, low, close, atr_n)
    out = {}
    for sym in close.columns:
        m = ma[sym].values
        a = atr_[sym].values
        state = 1
        pm = np.nan
        arr = np.zeros(len(m), dtype=bool)
        for i in range(len(m)):
            if np.isnan(m[i]) or np.isnan(a[i]):
                continue
            if i == 0 or np.isnan(pm):
                state = 1
                pm = m[i] - mult * a[i]
            elif state == 1:
                pm = max(pm, m[i] - mult * a[i])
                if m[i] < pm:
                    state = -1
                    pm = m[i] + mult * a[i]
            else:
                pm = min(pm, m[i] + mult * a[i])
                if m[i] > pm:
                    state = 1
                    pm = m[i] - mult * a[i]
            arr[i] = state == 1
        out[sym] = pd.Series(arr, index=close.index)
    return pd.DataFrame(out)


def bb_rsi_long(close, n_bb=200, mult=2.0, n_rsi=6):
    mid = sma(close, n_bb)
    sd = close.rolling(n_bb).std(ddof=0)
    lo = mid - mult * sd
    hi = mid + mult * sd
    r = rsi(close, n_rsi)
    long_sig = (r > 50) & (r.shift(1) <= 50) & (close > lo) & (close.shift(1) <= lo.shift(1))
    short_sig = (r < 50) & (r.shift(1) >= 50) & (close < hi) & (close.shift(1) >= hi.shift(1))
    out = {}
    for sym in close.columns:
        state = 0
        arr = np.zeros(len(close), dtype=bool)
        ls = long_sig[sym].values
        ss = short_sig[sym].values
        for i in range(len(arr)):
            if ls[i]:
                state = 1
            elif ss[i]:
                state = 0
            arr[i] = state == 1
        out[sym] = pd.Series(arr, index=close.index)
    return pd.DataFrame(out)


def macd_sma200_long(close):
    fast = ema(close, 12)
    slow = ema(close, 26)
    macd = fast - slow
    sig = ema(macd, 9)
    hist = macd - sig
    s200 = sma(close, 200)
    return (hist > 0) & (hist > hist.shift(1)) & (macd > sig) & (close > s200)


def hull_long(close, n=55):
    h = hma(close, n)
    return h > h.shift(2)


def ema_cross_long(close, fast=10, slow=20):
    return ema(close, fast) > ema(close, slow)


def golden_long(close, fast=50, slow=200):
    return sma(close, fast) > sma(close, slow)


def equal_weight(sig):
    cnt = sig.sum(axis=1)
    w = sig.astype(float).div(cnt.replace(0, np.nan), axis=0).fillna(0.0)
    return w


def run_strategy(name, sig, close, open_, start, end):
    w = equal_weight(sig)
    w_exec = w.shift(1).fillna(0.0)
    cost = (w_exec - w_exec.shift(1).fillna(0.0)).abs().sum(axis=1) * COST
    ret = next_open_returns(close, open_, w_exec, cost).loc[start:end]
    st = stats(ret)
    turn = float((w_exec.loc[start:end].diff().abs().sum(axis=1).sum() * 252.0 / len(ret)))
    return {
        'name': name,
        'cagr': st['cagr'],
        'mdd': st['mdd'],
        'sharpe': st['sharpe'],
        'avg_invested': float(w_exec.loc[start:end].sum(axis=1).mean()),
        'turnover_year': turn,
        'cost_drag_year': turn * COST,
        'ret': ret,
    }


def main():
    symbols = list(S.UNIVERSE)
    close, open_, high, low = load_ohlc(symbols + [S.BENCH], S.RESEARCH_END)
    common = close[symbols].dropna(how='any').index
    close = close.loc[common]
    open_ = open_.reindex(common)
    high = high.reindex(common)
    low = low.reindex(common)
    start = close.index[WARMUP]
    end = close.index[-1]
    px = close[symbols]
    op = open_[symbols]
    hi = high[symbols]
    lo = low[symbols]

    signals = {
        'BB+RSI(200,2,6)': bb_rsi_long(px),
        'MACD+SMA200': macd_sma200_long(px),
        'SuperTrend(10,3)': supertrend_long(px, hi, lo),
        'PMax(EMA20,ATR10x3)': pmax_long(px, hi, lo),
        'Hull(55)': hull_long(px),
        'GoldenCross(50,200)': golden_long(px),
        'EMA(10,20)': ema_cross_long(px),
    }

    rows = []
    paths = {}
    for name, sig in signals.items():
        r = run_strategy(name, sig, px, op, start, end)
        paths[name] = r.pop('ret')
        rows.append(r)

    n = len(px.columns)
    w_bh = pd.DataFrame(1.0 / n, index=px.index, columns=px.columns)
    cost_bh = pd.Series(0.0, index=px.index)
    cost_bh.loc[start] = COST
    bh = next_open_returns(px, op, w_bh, cost_bh).loc[start:end]
    bhs = stats(bh)
    bench = close[S.BENCH].pct_change().loc[start:end]
    bs = stats(bench)

    res = {
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'cutoff': S.RESEARCH_END,
        'sample': {'start': start.strftime('%Y-%m-%d'), 'end': end.strftime('%Y-%m-%d'),
                   'n_days': int(len(paths[list(paths)[0]])), 'n_assets': n},
        'execution': 'signal at close t, open t+1, one-way cost 0.12%, long-only equal weight',
        'strategies': rows,
        'basket_buy_hold': {'cagr': bhs['cagr'], 'mdd': bhs['mdd'], 'sharpe': bhs['sharpe']},
        'hs300': {'cagr': bs['cagr'], 'mdd': bs['mdd'], 'sharpe': bs['sharpe']},
    }
    with io.open(OUT, 'w', encoding='utf-8', newline='') as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)

    print('TV top strategies | ETF panel | %s ~ %s | n=%d' % (
        res['sample']['start'], res['sample']['end'], res['sample']['n_days']))
    print('%-22s %8s %8s %8s %8s %8s %8s' % ('strategy', 'CAGR', 'MDD', 'Sharpe', 'invest', 'turn/yr', 'cost/yr'))
    for r in rows:
        print('%-22s %7.2f%% %7.2f%% %8.2f %8.2f %8.2f %7.2f%%' % (
            r['name'], r['cagr'] * 100, r['mdd'] * 100, r['sharpe'],
            r['avg_invested'], r['turnover_year'], r['cost_drag_year'] * 100))
    print('%-22s %7.2f%% %7.2f%% %8.2f' % ('10-ETF buy&hold', bhs['cagr'] * 100,
                                            bhs['mdd'] * 100, bhs['sharpe']))
    print('%-22s %7.2f%% %7.2f%% %8.2f' % ('HS300', bs['cagr'] * 100, bs['mdd'] * 100, bs['sharpe']))
    print('OUT', OUT)


if __name__ == '__main__':
    main()