# -*- coding: utf-8 -*-
"""可转债宽度闸门对比：趋势闸 vs 底部加仓 vs 常开。

只做研究，不改实盘。数据用 data_cb2 的 2019-2026 日线面板。
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E  # noqa: E402

N = 30
COST = E.COST
STOP = E.STOP


def breadth_series(P):
    return (P > P.rolling(E.GATE_MA).mean()).sum(axis=1) / P.notna().sum(axis=1)


def target_list(P, A, day):
    listed = P.notna().cumsum()
    liq = A.rolling(20, min_periods=10).median()
    ok = ((P.loc[day] >= E.PMIN) & (P.loc[day] <= E.PMAX) &
          (listed.loc[day] >= E.LISTED) & (liq.loc[day] >= E.LIQ) & P.loc[day].notna())
    rp = P.loc[day].rank(pct=True)
    rl = (-liq.loc[day]).rank(pct=True)
    s = (rp + E.LIQ_TILT * rl)[ok].sort_values()
    return list(s.head(N).index)


def gate_f(name, b):
    """返回目标仓位比例 0~1。b 是当日宽度。"""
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
    if name == 'inverse':
        return float(np.clip(1.05 - 0.45 * b, 0.40, 1.0))
    if name == 'band':
        if b < 0.20:
            return 0.35
        if b < 0.50:
            return 0.65
        return 1.0
    if name == 'trend_partial':
        return 1.0 if b > 0.50 else 0.65
    raise ValueError(name)


def backtest(P, A, gate_name, start='2019-01-02', end='2026-12-07'):
    B = breadth_series(P)
    rets = P.pct_change()
    # 每周最后一个交易日调仓
    weeks = pd.Series(P.index, index=P.index).resample('W-FRI').last().dropna()
    reb_dates = [d for d in weeks.values if pd.Timestamp(start) <= d <= pd.Timestamp(end)]
    reb_set = set(pd.Timestamp(d) for d in reb_dates)

    nav = 1.0
    weights = {}
    records = []
    navs = []
    last_reb = None
    turnover_sum = 0.0

    for day in P.index:
        if day < pd.Timestamp(start) or day > pd.Timestamp(end):
            continue

        # 当日收益（先按昨日权重）
        port_ret = 0.0
        for s, w in list(weights.items()):
            r = rets.at[day, s] if s in rets.columns else np.nan
            if pd.notna(r):
                port_ret += w * float(r)
        nav *= (1.0 + port_ret)
        # 权重随涨跌漂移
        if weights and port_ret != -1:
            weights = {s: w * (1.0 + (rets.at[day, s] if s in rets.columns and pd.notna(rets.at[day, s]) else 0.0)) / (1.0 + port_ret)
                       for s, w in weights.items()}

        # 止损：收盘跌破 90，按收盘卖出
        for s in list(weights):
            px = P.at[day, s] if s in P.columns else np.nan
            if pd.notna(px) and px < STOP:
                w = weights.pop(s)
                nav *= (1.0 - w * COST)
                turnover_sum += w

        # 调仓
        if day in reb_set:
            b = float(B.loc[day]) if pd.notna(B.loc[day]) else 0.0
            f = gate_f(gate_name, b)
            tg = target_list(P, A, day) if f > 0 else []
            target = {s: f / len(tg) for s in tg} if tg else {}
            cur = dict(weights)
            delta = 0.0
            all_s = set(cur) | set(target)
            for s in all_s:
                delta += abs(target.get(s, 0.0) - cur.get(s, 0.0))
            cost = delta * COST
            nav *= (1.0 - cost)
            turnover_sum += delta
            weights = target
            last_reb = day

        navs.append((day, nav, sum(weights.values()), len(weights)))

    df = pd.DataFrame(navs, columns=['date', 'nav', 'exposure', 'n']).set_index('date')
    if len(df) < 2:
        return df, {}
    total = df['nav'].iloc[-1] - 1.0
    years = (df.index[-1] - df.index[0]).days / 365.25
    cagr = (df['nav'].iloc[-1]) ** (1.0 / years) - 1.0 if years > 0 else np.nan
    dd = (df['nav'] / df['nav'].cummax() - 1.0).min()
    daily = df['nav'].pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(252) if daily.std() > 0 else np.nan
    calmar = cagr / abs(dd) if dd < 0 else np.nan
    y26 = df.loc[df.index >= '2026-01-01', 'nav']
    ret26 = y26.iloc[-1] / y26.iloc[0] - 1.0 if len(y26) > 1 else np.nan
    return df, dict(total=total, cagr=cagr, dd=dd, sharpe=sharpe, calmar=calmar,
                    ret26=ret26, exposure=float(df['exposure'].mean()),
                    turnover=turnover_sum, years=years)


def main():
    P, A = E.load_panel()
    names = ['trend50', 'always', 'bottom_60', 'bottom_80', 'inverse', 'band', 'trend_partial']
    print('数据 %s ~ %s，%d 只' % (P.index.min().date(), P.index.max().date(), P.shape[1]))
    print('%-14s %8s %8s %8s %6s %6s %8s %8s %8s' % (
        'gate', '总收益', '年化', '回撤', 'Sharpe', 'Calmar', '2026', '均仓位', '换手'))
    for name in names:
        df, m = backtest(P, A, name)
        print('%-14s %7.1f%% %7.1f%% %7.1f%% %6.2f %6.2f %7.1f%% %7.0f%% %8.0f%%' % (
            name, m['total'] * 100, m['cagr'] * 100, m['dd'] * 100,
            m['sharpe'], m['calmar'], m['ret26'] * 100, m['exposure'] * 100,
            m['turnover'] * 100))
        df.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'research_%s.csv' % name),
                  encoding='utf-8')


if __name__ == '__main__':
    main()
