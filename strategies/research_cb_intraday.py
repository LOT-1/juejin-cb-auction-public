# -*- coding: utf-8 -*-
"""可转债日线 T+0 近似回测：开盘买、日内止盈止损、收盘平。

数据是 1d 的 open/high/low/close/amount，没有分钟线。用它验证
"强势债回踩买 / 冲高卖" 这类日内策略有没有正期望，不能当实盘收益。
"""
import glob
import json
import math
import os

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'data_cb2')


def load():
    frames = {}
    for path in glob.glob(os.path.join(DATA, '*.csv')):
        try:
            d = pd.read_csv(path, parse_dates=['eob'])
        except Exception:
            continue
        if len(d) < 80:
            continue
        d = d.sort_values('eob').set_index('eob')
        d.index = d.index.tz_localize(None)
        sym = str(d['symbol'].iloc[-1])
        if d.index[-1] < pd.Timestamp('2026-10-01'):
            continue
        frames[sym] = d[['open', 'high', 'low', 'close', 'amount', 'volume']].astype(float)
    close = pd.DataFrame({k: v['close'] for k, v in frames.items()}).sort_index()
    op = pd.DataFrame({k: v['open'] for k, v in frames.items()}).reindex_like(close)
    hi = pd.DataFrame({k: v['high'] for k, v in frames.items()}).reindex_like(close)
    lo = pd.DataFrame({k: v['low'] for k, v in frames.items()}).reindex_like(close)
    amt = pd.DataFrame({k: v['amount'] for k, v in frames.items()}).reindex_like(close)
    return close, op, hi, lo, amt


def stats(eq, rets, trades):
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    mdd = float((eq / eq.cummax() - 1).min())
    shar = float(rets.mean() / rets.std() * math.sqrt(252)) if rets.std() > 0 else 0
    win = float((trades['ret'] > 0).mean()) if len(trades) else 0
    avg = float(trades['ret'].mean()) if len(trades) else 0
    return dict(cagr=cagr * 100, mdd=mdd * 100, sharpe=shar, win=win * 100, avg=avg * 100,
                trades=len(trades), eq=float(eq.iloc[-1]))


def backtest(close, op, hi, lo, amt, mode='mom', maxpos=5, cost=0.001, gate=True,
             start='2019-01-02', end=None):
    close = close.loc[start:end]
    op = op.loc[start:end]
    hi = hi.loc[start:end]
    lo = lo.loc[start:end]
    amt = amt.loc[start:end]
    pre = close.shift(1)
    ma20 = close.rolling(20).mean()
    mom20 = close / close.shift(20) - 1.0
    liq20 = amt.rolling(20, min_periods=10).mean()
    valid = (liq20 >= 2e7) & (close >= 80) & (close <= 180) & close.notna()
    breadth = (close.pct_change() > 0).mean(axis=1)
    ok = breadth >= 0.45 if gate else pd.Series(True, index=close.index)

    equity = 1.0
    curve = []
    trades = []
    cols = list(close.columns)
    for t in close.index:
        if not bool(ok.get(t, False)):
            curve.append((t, equity, 0.0, 0))
            continue
        sig = (valid.shift(1).loc[t] & (mom20.shift(1).loc[t] > 0.0)
               & (close.shift(1).loc[t] > ma20.shift(1).loc[t]))
        idx = [c for c in cols if bool(sig.get(c, False))]
        if not idx:
            curve.append((t, equity, 0.0, 0))
            continue
        # 开盘不大幅高开才买
        cand = []
        for c in idx:
            o = float(op.at[t, c])
            pc = float(pre.at[t, c])
            if not (np.isfinite(o) and np.isfinite(pc) and pc > 0):
                continue
            if o > pc * 1.03 or o < pc * 0.97:
                continue
            cand.append((c, float(mom20.shift(1).at[t, c]), o))
        if not cand:
            curve.append((t, equity, 0.0, 0))
            continue
        cand.sort(key=lambda x: -x[1])
        sel = cand[:maxpos]
        day_ret = []
        for c, _, entry in sel:
            h = float(hi.at[t, c])
            l = float(lo.at[t, c])
            cl = float(close.at[t, c])
            if mode == 'mom':
                if l <= entry * 0.98:
                    r = -0.02
                elif h >= entry * 1.03:
                    r = 0.03
                else:
                    r = cl / entry - 1.0
            else:
                if h >= entry * 1.02:
                    r = 0.02
                elif l <= entry * 0.98:
                    r = -0.02
                else:
                    r = cl / entry - 1.0
            r -= cost
            day_ret.append(r)
            trades.append(dict(date=t, symbol=c, ret=r))
        port = float(np.mean(day_ret)) * (len(sel) / maxpos)
        equity *= (1 + port)
        curve.append((t, equity, port, len(sel)))

    cv = pd.DataFrame(curve, columns=['date', 'eq', 'ret', 'n']).set_index('date')
    tr = pd.DataFrame(trades)
    return stats(cv['eq'], cv['ret'], tr), cv, tr


def main():
    close, op, hi, lo, amt = load()
    print('panel', close.shape, close.index.min(), close.index.max(), flush=True)
    out = []
    for mode in ('mom', 'rev'):
        for maxpos in (3, 5, 8):
            for gate in (True, False):
                s, cv, tr = backtest(close, op, hi, lo, amt, mode=mode, maxpos=maxpos, gate=gate)
                s.update(mode=mode, maxpos=maxpos, gate=gate)
                s['oos'] = backtest(close, op, hi, lo, amt, mode=mode, maxpos=maxpos, gate=gate,
                                    start='2024-01-01')[0]
                out.append(s)
                print('%s maxpos=%d gate=%s CAGR %.1f%% MDD %.1f%% 胜率 %.1f%% 均 %.2f%% 交易 %d | OOS CAGR %.1f%% MDD %.1f%%' % (
                    mode, maxpos, gate, s['cagr'], s['mdd'], s['win'], s['avg'], s['trades'],
                    s['oos']['cagr'], s['oos']['mdd']), flush=True)
    with open(os.path.join(BASE, 'strategies', 'cb_intraday_research.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=str)


if __name__ == '__main__':
    main()
