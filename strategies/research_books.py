# -*- coding: utf-8 -*-
"""把《股票魔法师》《笑傲股市》《海龟交易法则》的核心规则做成 A 股日线组合回测。

这是“读书后的第一次迭代”，不是最终实盘策略：
- 前复权 OHLC，2019-2026，剔除 ST/BJSE；
- 信号收盘确认，次日开盘买入；止损/止盈/时间止损按收盘价执行；
- 没有涨跌停排队、滑点、分红再投；有幸存者偏差；
- 只用于判断方向，不构成收益承诺。
"""
import json
import math
import os
import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'data_all')
COST = 0.002


def load():
    close = pd.read_parquet(os.path.join(DATA, 'mx_close.parquet'))
    open_ = pd.read_parquet(os.path.join(DATA, 'mx_open.parquet')).reindex_like(close)
    high = pd.read_parquet(os.path.join(DATA, 'mx_high.parquet')).reindex_like(close)
    low = pd.read_parquet(os.path.join(DATA, 'mx_low.parquet')).reindex_like(close)
    amount = pd.read_parquet(os.path.join(DATA, 'mx_amount.parquet')).reindex_like(close)
    volume = pd.read_parquet(os.path.join(DATA, 'mx_volume.parquet')).reindex_like(close)
    uni = pd.read_csv(os.path.join(DATA, 'universe.csv'))
    names = dict(zip(uni.symbol, uni.name.fillna('')))
    keep = [c for c in close.columns if not c.startswith('BJSE')
            and 'ST' not in str(names.get(c, '')) and '退' not in str(names.get(c, ''))]
    return close[keep], open_[keep], high[keep], low[keep], amount[keep], volume[keep]


def metrics(daily, trades):
    eq = (1 + daily).cumprod()
    years = (daily.index[-1] - daily.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    mdd = float((eq / eq.cummax() - 1).min())
    shar = float(daily.mean() / daily.std() * math.sqrt(252)) if daily.std() > 0 else 0
    win = float((trades.ret > 0).mean() * 100) if len(trades) else 0
    avg = float(trades.ret.mean() * 100) if len(trades) else 0
    return dict(cagr=cagr * 100, mdd=mdd * 100, sharpe=shar, trades=len(trades),
                win=win, avg=avg, eq=float(eq.iloc[-1]))


def simulate(close, open_, high, low, amount, volume, signal, name,
             maxpos=5, stop=0.08, target=0.25, maxhold=20, exit_ma=None,
             risk_pct=None, atr_stop=None, exit_break=None, market_gate=None,
             start='2019-01-02', end='2026-12-07'):
    dates = close.loc[start:end].index
    sig = signal.reindex(dates).fillna(False)
    cash = 1.0
    pos = {}
    trades = []
    daily = []
    pending = None
    atr = (high - low).rolling(20).mean()
    for i, t in enumerate(dates):
        # 1) 开盘执行昨日信号
        if pending is not None and len(pos) < maxpos:
            candidates = pending
            if market_gate is not None and not bool(market_gate.get(t, False)):
                candidates = []
            for sym in candidates:
                if sym in pos or len(pos) >= maxpos:
                    continue
                px = open_.at[t, sym] if sym in open_.columns else np.nan
                if pd.isna(px) or px <= 0:
                    continue
                eq = cash + sum(sh * close.at[t, s] for s, (sh, ep, ed, st) in pos.items())
                if risk_pct is not None and atr_stop is not None:
                    a = atr.at[t, sym]
                    if pd.isna(a) or a <= 0:
                        continue
                    stop_pct = max(0.02, min(0.12, atr_stop * a / px))
                    size = eq * risk_pct / stop_pct
                else:
                    size = eq / maxpos
                size = min(size, cash)
                if size < eq * 0.02:
                    continue
                sh = size / px
                cash -= size * (1 + COST / 2)
                stop_px = px * (1 - stop_pct) if risk_pct is not None else px * (1 - stop)
                pos[sym] = (sh, px, t, stop_px)
        pending = None

        # 2) 收盘处理卖出
        for sym in list(pos):
            sh, ep, ed, stop_px = pos[sym]
            px = close.at[t, sym]
            if pd.isna(px):
                continue
            n = (t - ed).days if hasattr(t - ed, 'days') else len(dates[dates.get_loc(ed):i + 1])
            reason = None
            if px <= stop_px:
                reason = 'stop'
            elif target and px >= ep * (1 + target):
                reason = 'target'
            elif exit_ma is not None and pd.notna(exit_ma.at[t, sym]) and px < exit_ma.at[t, sym]:
                reason = 'ma'
            elif exit_break is not None and pd.notna(exit_break.at[t, sym]) and px < exit_break.at[t, sym]:
                reason = 'break'
            elif maxhold and i - dates.get_loc(ed) >= maxhold:
                reason = 'time'
            if reason:
                cash += sh * px * (1 - COST / 2)
                trades.append(dict(symbol=sym, entry=ed, exit=t, ep=ep, xp=px,
                                   ret=px / ep - 1 - COST, reason=reason))
                del pos[sym]

        # 3) 记录今日收盘信号，明日开盘执行
        row = sig.loc[t]
        syms = list(row.index[row.fillna(False).values])
        if syms:
            # 按 RS / 成交额排序，取最强
            syms.sort(key=lambda s: -float(amount.at[t, s]) if pd.notna(amount.at[t, s]) else 0)
            pending = syms[:maxpos]

        # 4) 收盘估值
        eq = cash + sum(sh * close.at[t, s] for s, (sh, ep, ed, st) in pos.items())
        daily.append((t, eq / (daily[0][1] if daily else 1) - 1 if False else eq))

    # 日收益：用 equity 差分
    eqs = pd.Series([x[1] for x in daily], index=dates)
    daily_ret = eqs.pct_change().fillna(eqs.iloc[0] - 1)
    return metrics(daily_ret, pd.DataFrame(trades)) | {'name': name, 'signal_days': int(sig.sum().sum()),
                                                      'eq_series': eqs}


def main():
    close, open_, high, low, amount, volume = load()
    ma50 = close.rolling(50).mean()
    ma150 = close.rolling(150).mean()
    ma200 = close.rolling(200).mean()
    ma200_up = ma200 > ma200.shift(20)
    low52 = low.rolling(250).min()
    high52 = high.rolling(250).max()
    vol20 = volume.rolling(20).mean()
    rs = close.pct_change(126)
    rs_rank = rs.rank(axis=1, pct=True)
    breakout20 = close > high.rolling(20).max().shift(1)
    breakout55 = close > high.rolling(55).max().shift(1)
    trend = ((close > ma50) & (close > ma150) & (close > ma200)
             & (ma50 > ma150) & (ma150 > ma200) & ma200_up
             & (close >= low52 * 1.30) & (close >= high52 * 0.75))
    gate = trend & (rs_rank >= 0.70)
    mother = gate & breakout20 & (volume > vol20 * 1.2)
    pullback = gate & (low <= ma50 * 1.02) & (close > ma50)
    canslim = ((close > ma50) & (close > ma200) & (close / high52 >= 0.85)
               & (rs_rank >= 0.80) & breakout20 & (volume > vol20 * 1.5))
    turtle20 = breakout20 & (close > ma200)
    turtle55 = breakout55 & (close > ma200)
    hs = pd.read_csv(os.path.join(BASE, 'desk', 'data', 'SHSE_510300.csv'),
                     parse_dates=['eob'], index_col='eob')['close'].sort_index().reindex(close.index).ffill()
    market_gate = hs > hs.rolling(200).mean()
    bt = {}
    for name, sig in (('Minervini突破', mother), ('Minervini回踩', pullback),
                      ('CANSLIM简化', canslim), ('海龟20日突破', turtle20), ('海龟55日突破', turtle55)):
        for use_gate in (False, True):
            tag = name + ('+M' if use_gate else '')
            r = simulate(close, open_, high, low, amount, volume, sig, tag,
                         maxpos=5, stop=0.08, target=0.25, maxhold=20, exit_ma=ma50,
                         market_gate=market_gate if use_gate else None)
            bt[tag] = {k: v for k, v in r.items() if k != 'eq_series'}
            print('%-18s CAGR %6.2f%% MDD %6.1f%% 夏普 %.2f 交易 %4d 胜率 %.1f%% 均收益 %+.2f%%' % (
                tag, r['cagr'], r['mdd'], r['sharpe'], r['trades'], r['win'], r['avg']), flush=True)
    # 海龟风险版：1% 风险 + 2ATR 止损 + 20日低点退出
    r = simulate(close, open_, high, low, amount, volume, turtle55, '海龟55风险版',
                 maxpos=5, stop=0.08, target=0, maxhold=40, exit_break=low.rolling(20).min().shift(1),
                 risk_pct=0.01, atr_stop=2, market_gate=None)
    bt['海龟55风险版'] = {k: v for k, v in r.items() if k != 'eq_series'}
    print('%-18s CAGR %6.2f%% MDD %6.1f%% 夏普 %.2f 交易 %4d 胜率 %.1f%% 均收益 %+.2f%%' % (
        '海龟55风险版', r['cagr'], r['mdd'], r['sharpe'], r['trades'], r['win'], r['avg']), flush=True)
    with open(os.path.join(BASE, 'strategies', 'books_research.json'), 'w', encoding='utf-8') as fh:
        json.dump(bt, fh, ensure_ascii=False, indent=1)


main()
