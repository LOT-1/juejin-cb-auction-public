# -*- coding: utf-8 -*-
"""可转债策略研究 v2：低价 + 弹性/反转/流动性，向量化回测。"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E  # noqa: E402

COST = E.COST
STOP = E.STOP


def build(P, A):
    R = P.pct_change()
    B = (P > P.rolling(E.GATE_MA).mean()).sum(axis=1) / P.notna().sum(axis=1)
    liq = A.rolling(20, min_periods=10).median()
    vol20 = R.rolling(20, min_periods=10).std()
    ret5 = P.pct_change(5)
    ret20 = P.pct_change(20)
    avg20 = A.rolling(20, min_periods=10).mean()
    surge = A / avg20.replace(0, np.nan)
    listed = P.notna().cumsum()
    return R, B, liq, vol20, ret5, ret20, surge, listed


def gate_f(name, b):
    if name == 'trend50':
        return 1.0 if b > 0.50 else 0.0
    if name == 'always':
        return 1.0
    if name == 'bottom_60':
        if b < 0.25:
            return 0.60
        if b < 0.50:
            return 0.75
        return 1.0
    if name == 'bottom_80':
        if b < 0.25:
            return 0.80
        if b < 0.50:
            return 0.90
        return 1.0
    raise ValueError(name)


def make_target(day, P, A, liq, vol20, ret5, ret20, surge, listed, n, score_mode):
    ok = ((P.loc[day] >= E.PMIN) & (P.loc[day] <= E.PMAX) &
          (listed.loc[day] >= E.LISTED) & (liq.loc[day] >= E.LIQ) & P.loc[day].notna())
    if ok.sum() < 3:
        return []
    rp = P.loc[day].rank(pct=True)
    rl = (-liq.loc[day]).rank(pct=True)
    score = rp + 0.2 * rl
    if 'vol' in score_mode:
        score = score + 0.30 * vol20.loc[day].rank(pct=True)
    if 'rev' in score_mode:
        score = score + 0.30 * (-ret5.loc[day]).rank(pct=True)
    if 'mom' in score_mode:
        score = score + 0.30 * ret20.loc[day].rank(pct=True)
    if 'surge' in score_mode:
        score = score + 0.30 * surge.loc[day].rank(pct=True)
    s = score[ok].sort_values()
    return list(s.head(n).index)


def backtest(P, A, prepared, gate, n, score_mode, start='2019-01-02', end='2026-12-07'):
    R, B, liq, vol20, ret5, ret20, surge, listed = prepared
    cols = list(P.columns)
    n_assets = len(cols)
    Pv = P.values
    Rv = np.nan_to_num(R.values, nan=0.0)
    dates = P.index
    start_i = int(np.searchsorted(dates, pd.Timestamp(start)))
    end_i = int(np.searchsorted(dates, pd.Timestamp(end), side='right'))
    weeks = pd.Series(dates, index=dates).resample('W-FRI').last().dropna()
    reb = set(pd.Timestamp(d) for d in weeks.values if pd.Timestamp(start) <= d <= pd.Timestamp(end))

    w = np.zeros(n_assets)
    nav = 1.0
    navs = []
    turnover = 0.0
    for i in range(start_i, end_i):
        day = dates[i]
        r = Rv[i]
        port = float(np.dot(w, r))
        nav *= (1.0 + port)
        if port != -1:
            w = w * (1.0 + r) / (1.0 + port)
        # 止损
        stop_mask = (Pv[i] < STOP) & (w > 0)
        if stop_mask.any():
            sold = float(w[stop_mask].sum())
            nav *= (1.0 - sold * COST)
            turnover += sold
            w[stop_mask] = 0.0

        if day in reb:
            b = float(B.loc[day]) if pd.notna(B.loc[day]) else 0.0
            f = gate_f(gate, b)
            tg = make_target(day, P, A, liq, vol20, ret5, ret20, surge, listed, n, score_mode) if f > 0 else []
            target = np.zeros(n_assets)
            if tg:
                target[[cols.index(s) for s in tg]] = f / len(tg)
            delta = float(np.abs(target - w).sum())
            nav *= (1.0 - delta * COST)
            turnover += delta
            w = target

        navs.append((day, nav, float(w.sum()), int((w > 0).sum())))

    df = pd.DataFrame(navs, columns=['date', 'nav', 'exposure', 'n']).set_index('date')
    if len(df) < 2:
        return {}
    total = df['nav'].iloc[-1] - 1.0
    years = (df.index[-1] - df.index[0]).days / 365.25
    cagr = df['nav'].iloc[-1] ** (1.0 / years) - 1.0
    dd = (df['nav'] / df['nav'].cummax() - 1.0).min()
    daily = df['nav'].pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(252) if daily.std() > 0 else np.nan
    calmar = cagr / abs(dd) if dd < 0 else np.nan
    y26 = df.loc[df.index >= '2026-01-01', 'nav']
    ret26 = y26.iloc[-1] / y26.iloc[0] - 1.0 if len(y26) > 1 else np.nan
    # 2024 起样本外
    oos = df.loc[df.index >= '2024-01-01', 'nav']
    oos_ret = oos.iloc[-1] / oos.iloc[0] - 1.0 if len(oos) > 1 else np.nan
    oos_years = (oos.index[-1] - oos.index[0]).days / 365.25
    oos_cagr = oos.iloc[-1] ** (1.0 / oos_years) - 1.0 if oos_years > 0 else np.nan
    oos_dd = (oos / oos.cummax() - 1.0).min()
    return dict(total=total, cagr=cagr, dd=dd, sharpe=sharpe, calmar=calmar,
                ret26=ret26, exposure=float(df['exposure'].mean()),
                turnover=turnover, oos_ret=oos_ret, oos_cagr=oos_cagr, oos_dd=oos_dd)


def main():
    P, A = E.load_panel()
    prep = build(P, A)
    cases = [
        ('base_n30_b60', 'bottom_60', 30, 'base'),
        ('base_n20_b60', 'bottom_60', 20, 'base'),
        ('base_n15_b60', 'bottom_60', 15, 'base'),
        ('base_n10_b60', 'bottom_60', 10, 'base'),
        ('base_n20_always', 'always', 20, 'base'),
        ('vol_n30_b60', 'bottom_60', 30, 'vol'),
        ('rev_n30_b60', 'bottom_60', 30, 'rev'),
        ('mom_n30_b60', 'bottom_60', 30, 'mom'),
        ('surge_n30_b60', 'bottom_60', 30, 'surge'),
        ('vol_n20_b60', 'bottom_60', 20, 'vol'),
        ('vol_n15_b60', 'bottom_60', 15, 'vol'),
        ('vol_n10_b60', 'bottom_60', 10, 'vol'),
        ('vol_n30_always', 'always', 30, 'vol'),
        ('vol_n30_trend', 'trend50', 30, 'vol'),
        ('vol_n15_trend', 'trend50', 15, 'vol'),
    ]
    print('数据 %s ~ %s，%d 只' % (P.index.min().date(), P.index.max().date(), P.shape[1]))
    print('%-16s %7s %7s %7s %6s %6s %7s %7s %7s %7s' % (
        'case', '年化', '回撤', 'Sharpe', 'Calmar', '2026', '均仓', 'OOS年化', 'OOS回撤', '换手'))
    for name, gate, n, score in cases:
        m = backtest(P, A, prep, gate, n, score)
        print('%-16s %6.1f%% %6.1f%% %6.2f %6.2f %6.1f%% %6.0f%% %6.1f%% %6.1f%% %6.0f%%' % (
            name, m['cagr'] * 100, m['dd'] * 100, m['sharpe'], m['calmar'],
            m['ret26'] * 100, m['exposure'] * 100, m['oos_cagr'] * 100,
            m['oos_dd'] * 100, m['turnover'] * 100))


if __name__ == '__main__':
    main()
