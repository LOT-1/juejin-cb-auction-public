# -*- coding: utf-8 -*-
"""可转债策略研究 v3：高弹性动量（高价债）对比低价债。"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E  # noqa: E402
import research_v2 as V  # noqa: E402

COST = E.COST


def make_target(day, P, A, liq, vol20, ret5, ret20, surge, listed, n, pmin, pmax, score_mode):
    ok = ((P.loc[day] >= pmin) & (P.loc[day] <= pmax) &
          (listed.loc[day] >= E.LISTED) & (liq.loc[day] >= 1e7) & P.loc[day].notna())
    if ok.sum() < 3:
        return []
    if score_mode == 'momentum':
        score = 0.55 * ret20.loc[day].rank(pct=True) + 0.30 * vol20.loc[day].rank(pct=True) + 0.15 * (-liq.loc[day]).rank(pct=True)
    elif score_mode == 'vol':
        score = 0.60 * vol20.loc[day].rank(pct=True) + 0.25 * ret20.loc[day].rank(pct=True) + 0.15 * (-liq.loc[day]).rank(pct=True)
    elif score_mode == 'reversal':
        score = 0.55 * (-ret5.loc[day]).rank(pct=True) + 0.30 * vol20.loc[day].rank(pct=True) + 0.15 * (-liq.loc[day]).rank(pct=True)
    else:
        raise ValueError(score_mode)
    s = score[ok].sort_values(ascending=False)
    return list(s.head(n).index)


def backtest(P, A, prepared, gate, n, pmin, pmax, score_mode, stop=90.0, start='2019-01-02', end='2026-12-07'):
    R, B, liq, vol20, ret5, ret20, surge, listed = prepared
    cols = list(P.columns)
    Pv = P.values
    Rv = np.nan_to_num(R.values, nan=0.0)
    dates = P.index
    start_i = int(np.searchsorted(dates, pd.Timestamp(start)))
    end_i = int(np.searchsorted(dates, pd.Timestamp(end), side='right'))
    weeks = pd.Series(dates, index=dates).resample('W-FRI').last().dropna()
    reb = set(pd.Timestamp(d) for d in weeks.values if pd.Timestamp(start) <= d <= pd.Timestamp(end))

    w = np.zeros(len(cols))
    nav = 1.0
    navs = []
    for i in range(start_i, end_i):
        day = dates[i]
        r = Rv[i]
        port = float(np.dot(w, r))
        nav *= (1.0 + port)
        if port != -1:
            w = w * (1.0 + r) / (1.0 + port)
        stop_mask = (Pv[i] < stop) & (w > 0)
        if stop_mask.any():
            nav *= (1.0 - float(w[stop_mask].sum()) * COST)
            w[stop_mask] = 0.0
        if day in reb:
            b = float(B.loc[day]) if pd.notna(B.loc[day]) else 0.0
            f = V.gate_f(gate, b)
            tg = make_target(day, P, A, liq, vol20, ret5, ret20, surge, listed, n, pmin, pmax, score_mode) if f > 0 else []
            target = np.zeros(len(cols))
            if tg:
                target[[cols.index(s) for s in tg]] = f / len(tg)
            nav *= (1.0 - float(np.abs(target - w).sum()) * COST)
            w = target
        navs.append((day, nav, float(w.sum()), int((w > 0).sum())))

    df = pd.DataFrame(navs, columns=['date', 'nav', 'exposure', 'n']).set_index('date')
    total = df['nav'].iloc[-1] - 1.0
    years = (df.index[-1] - df.index[0]).days / 365.25
    cagr = df['nav'].iloc[-1] ** (1.0 / years) - 1.0
    dd = (df['nav'] / df['nav'].cummax() - 1.0).min()
    daily = df['nav'].pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(252) if daily.std() > 0 else np.nan
    calmar = cagr / abs(dd) if dd < 0 else np.nan
    y26 = df.loc[df.index >= '2026-01-01', 'nav']
    ret26 = y26.iloc[-1] / y26.iloc[0] - 1.0 if len(y26) > 1 else np.nan
    oos = df.loc[df.index >= '2024-01-01', 'nav']
    oos_years = (oos.index[-1] - oos.index[0]).days / 365.25
    oos_cagr = oos.iloc[-1] ** (1.0 / oos_years) - 1.0 if oos_years > 0 else np.nan
    oos_dd = (oos / oos.cummax() - 1.0).min()
    return dict(cagr=cagr, dd=dd, sharpe=sharpe, calmar=calmar, ret26=ret26,
                exposure=float(df['exposure'].mean()), oos_cagr=oos_cagr, oos_dd=oos_dd)


def main():
    P, A = E.load_panel()
    prep = V.build(P, A)
    cases = [
        ('hp_mom_n10_a', 'always', 10, 100, 200, 'momentum', 90),
        ('hp_mom_n15_a', 'always', 15, 100, 200, 'momentum', 90),
        ('hp_mom_n20_a', 'always', 20, 100, 200, 'momentum', 90),
        ('hp_vol_n15_a', 'always', 15, 100, 200, 'vol', 90),
        ('hp_rev_n15_a', 'always', 15, 100, 200, 'reversal', 90),
        ('hp_mom_n10_t', 'trend50', 10, 100, 200, 'momentum', 90),
        ('hp_mom_n15_t', 'trend50', 15, 100, 200, 'momentum', 90),
        ('hp_mom_n10_b', 'bottom_60', 10, 100, 200, 'momentum', 90),
    ]
    print('%-16s %7s %7s %7s %6s %6s %7s %7s %7s' % (
        'case', '年化', '回撤', 'Sharpe', 'Calmar', '2026', '均仓', 'OOS年化', 'OOS回撤'))
    for c in cases:
        name, gate, n, pmin, pmax, score, stop = c
        m = backtest(P, A, prep, gate, n, pmin, pmax, score, stop)
        print('%-16s %6.1f%% %6.1f%% %6.2f %6.2f %6.1f%% %6.0f%% %6.1f%% %6.1f%%' % (
            name, m['cagr'] * 100, m['dd'] * 100, m['sharpe'], m['calmar'],
            m['ret26'] * 100, m['exposure'] * 100, m['oos_cagr'] * 100, m['oos_dd'] * 100))


if __name__ == '__main__':
    main()
