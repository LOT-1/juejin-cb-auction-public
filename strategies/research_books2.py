# -*- coding: utf-8 -*-
"""书系策略第二轮：把“大盘方向 M”和“买强/买回踩”做成可比的组合回测。"""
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


def simulate(close, open_, high, low, amount, signal, name, maxpos=5, stop=0.08,
             target=0.25, maxhold=20, exit_ma=None, risk_pct=None, atr_stop=None,
             exit_break=None, market_gate=None, start='2019-01-02', end='2026-12-07', rank=None):
    dates = close.loc[start:end].index
    sig = signal.reindex(dates).fillna(False)
    cash = 1.0
    pos = {}
    trades = []
    daily = []
    pending = None
    atr = (high - low).rolling(20).mean()
    for i, t in enumerate(dates):
        # 1) 开盘执行昨日收盘信号
        if pending and len(pos) < maxpos:
            candidates = pending if (market_gate is None or bool(market_gate.get(t, False))) else []
            for sym in candidates:
                if sym in pos or len(pos) >= maxpos:
                    continue
                px = open_.at[t, sym] if sym in open_.columns else np.nan
                if pd.isna(px) or px <= 0:
                    continue
                eq = cash + sum(sh * (open_.at[t, s] if pd.notna(open_.at[t, s]) else close.at[t, s])
                                for s, (sh, ep, ed, st) in pos.items())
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

        # 2) 收盘卖出
        for sym in list(pos):
            sh, ep, ed, stop_px = pos[sym]
            px = close.at[t, sym]
            if pd.isna(px):
                continue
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

        # 3) 生成明日信号
        syms = list(sig.columns[sig.loc[t].fillna(False).values])
        if syms:
            key = rank if rank is not None else amount
            syms.sort(key=lambda s: -float(key.at[t, s]) if pd.notna(key.at[t, s]) else 0)
            pending = syms[:maxpos]

        # 4) 收盘估值
        eq = cash + sum(sh * close.at[t, s] for s, (sh, ep, ed, st) in pos.items())
        daily.append((t, eq))

    eqs = pd.Series([x[1] for x in daily], index=dates)
    daily_ret = eqs.pct_change().fillna(eqs.iloc[0] - 1)
    return metrics(daily_ret, pd.DataFrame(trades)) | {'name': name, 'eq_series': eqs}


def main():
    close, open_, high, low, amount, volume = load()
    ma50 = close.rolling(50).mean()
    ma150 = close.rolling(150).mean()
    ma200 = close.rolling(200).mean()
    ma200_up = ma200 > ma200.shift(20)
    low52 = low.rolling(250).min()
    high52 = high.rolling(250).max()
    vol20 = volume.rolling(20).mean()
    rs_rank = close.pct_change(126).rank(axis=1, pct=True)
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
    turtle55 = breakout55 & (close > ma200)
    hs = pd.read_csv(os.path.join(BASE, 'desk', 'data', 'SHSE_510300.csv'),
                     parse_dates=['eob'], index_col='eob')['close'].sort_index().reindex(close.index).ffill()
    breadth = (close > ma50).mean(axis=1).fillna(0.5)
    gates = {
        '无': None,
        'M200': hs > hs.rolling(200).mean(),
        'M50': hs > hs.rolling(50).mean(),
        'M200+宽度50': (hs > hs.rolling(200).mean()) & (breadth > 0.50),
        'M200+宽度55': (hs > hs.rolling(200).mean()) & (breadth > 0.55),
    }
    # 1) 先看“买强 vs 买回踩”和 M 的作用
    base = {}
    for name, sig in (('Minervini突破', mother), ('Minervini回踩', pullback),
                      ('CANSLIM简化', canslim), ('海龟55突破', turtle55)):
        for gname, g in gates.items():
            r = simulate(close, open_, high, low, amount, sig, name + '+' + gname,
                         maxpos=5, stop=0.08, target=0.25, maxhold=20, exit_ma=ma50,
                         market_gate=g)
            base[r['name']] = {k: v for k, v in r.items() if k != 'eq_series'}
            print('%-24s CAGR %6.2f%% MDD %6.1f%% 夏普 %.2f 交易 %4d 胜率 %.1f%% 均收益 %+.2f%%' % (
                r['name'], r['cagr'], r['mdd'], r['sharpe'], r['trades'], r['win'], r['avg']), flush=True)

    # 2) CANSLIM+M200 参数粗扫（只用全样本，避免过拟合）
    grid = []
    for mp in (3, 5, 8):
        for st in (0.05, 0.08, 0.12):
            for hold in (10, 20, 40):
                r = simulate(close, open_, high, low, amount, canslim, 'CANSLIM+M200',
                             maxpos=mp, stop=st, target=0.25, maxhold=hold, exit_ma=ma50,
                             market_gate=gates['M200'])
                grid.append(dict(maxpos=mp, stop=st, hold=hold, **{k: v for k, v in r.items() if k != 'eq_series'}))
    grid = sorted(grid, key=lambda x: (-x['sharpe'], -x['cagr']))
    print('\nCANSLIM 参数前 8（按夏普）:')
    for x in grid[:8]:
        print('pos=%d stop=%.2f hold=%d CAGR %.2f%% MDD %.1f%% 夏普 %.2f 交易 %d 胜率 %.1f%%' % (
            x['maxpos'], x['stop'], x['hold'], x['cagr'], x['mdd'], x['sharpe'], x['trades'], x['win']))

    # 3) 海龟55 纯规则 + 风险版
    turtle_grid = []
    for mp in (3, 5, 8):
        for st in (0.05, 0.08, 0.12):
            r = simulate(close, open_, high, low, amount, turtle55, '海龟55+M200',
                         maxpos=mp, stop=st, target=0, maxhold=40,
                         exit_break=low.rolling(20).min().shift(1), market_gate=gates['M200'])
            turtle_grid.append(dict(maxpos=mp, stop=st, risk=None,
                                    **{k: v for k, v in r.items() if k != 'eq_series'}))
            for risk in (0.01, 0.02):
                rr = simulate(close, open_, high, low, amount, turtle55, '海龟55风险+M200',
                              maxpos=mp, stop=st, target=0, maxhold=40,
                              exit_break=low.rolling(20).min().shift(1), risk_pct=risk, atr_stop=2,
                              market_gate=gates['M200'])
                turtle_grid.append(dict(maxpos=mp, stop=st, risk=risk,
                                        **{k: v for k, v in rr.items() if k != 'eq_series'}))
    turtle_grid = sorted(turtle_grid, key=lambda x: (-x['sharpe'], -x['cagr']))
    print('\n海龟55 参数前 8（按夏普）:')
    for x in turtle_grid[:8]:
        print('pos=%d stop=%.2f risk=%s CAGR %.2f%% MDD %.1f%% 夏普 %.2f 交易 %d 胜率 %.1f%%' % (
            x['maxpos'], x['stop'], x['risk'], x['cagr'], x['mdd'], x['sharpe'], x['trades'], x['win']))

    # 4) 最优两组的 OOS 2024-2026
    oos = {}
    for tag, sig, kw in (
        ('CANSLIM_M200_5_8_20', canslim, dict(maxpos=5, stop=0.08, target=0.25, maxhold=20,
                                              exit_ma=ma50, market_gate=gates['M200'])),
        ('TURTLE55_M200_5_8_40', turtle55, dict(maxpos=5, stop=0.08, target=0, maxhold=40,
                                                exit_break=low.rolling(20).min().shift(1),
                                                market_gate=gates['M200'])),
        ('TURTLE55_RISK2_M200_8_8_40', turtle55, dict(maxpos=8, stop=0.08, target=0, maxhold=40,
                                                     exit_break=low.rolling(20).min().shift(1),
                                                     risk_pct=0.02, atr_stop=2, market_gate=gates['M200'])),
    ):
        r = simulate(close, open_, high, low, amount, sig, tag, start='2024-01-02', **kw)
        oos[tag] = {k: v for k, v in r.items() if k != 'eq_series'}
        print('OOS %-28s CAGR %6.2f%% MDD %6.1f%% 夏普 %.2f 交易 %d 胜率 %.1f%%' % (
            tag, r['cagr'], r['mdd'], r['sharpe'], r['trades'], r['win']))

    with open(os.path.join(BASE, 'strategies', 'books_research_v2.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(base=base, canslim_grid=grid, turtle_grid=turtle_grid, oos=oos),
                  fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
