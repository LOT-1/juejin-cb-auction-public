# -*- coding: utf-8 -*-
"""可转债"低价摊大饼"第一版：这是奔着"快增长"去的另一条腿。

规则（事先声明，不含未来函数）：
  1. 池子：全部在市可转债，剔除收盘价 <80（信用风险区）与 >130（强赎区）
  2. 排序：按收盘价从低到高（低价=债底厚、下修博弈空间大）
  3. 持仓：前 20 只等权，每 20 个交易日换一次
  4. 成本：单边 0.1%，按换手计
  5. 不设止损、不设大盘闸门——这就是它"快"的原因，也是它危险的原因

输出：全期年化 / 最大回撤 / 卡玛 / 逐年收益，和 511380 转债 ETF 对比。
"""
import glob
import os

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(os.path.dirname(BASE), 'data_cb')
HOLD = 20
TOPN = 20
LO, HI = 80.0, 130.0
REBAL = 20
COST = 0.001


def load():
    close, amount = {}, {}
    files = glob.glob(os.path.join(DIR, '*.csv'))
    for f in files:
        try:
            d = pd.read_csv(f)
            d['eob'] = pd.to_datetime(d['eob']).dt.tz_localize(None)
            d = d.drop_duplicates('eob').set_index('eob').sort_index()
            sym = os.path.basename(f)[:-4].replace('_', '.')
            close[sym] = pd.to_numeric(d['close'], errors='coerce')
            if 'amount' in d.columns:
                amount[sym] = pd.to_numeric(d['amount'], errors='coerce')
        except Exception:
            continue
    px = pd.DataFrame(close).sort_index()
    am = pd.DataFrame(amount).sort_index() if amount else None
    return px, am


def run(px, am):
    dates = list(px.index)
    if len(dates) < 300:
        return None
    rets = px.pct_change()
    liq = am.rolling(20).mean() if am is not None else None

    w = {}
    nav = [1.0]
    turnover_cost = 0.0
    n_reb = 0
    for i, dt in enumerate(dates[1:], 1):
        # 当日收益
        r = 0.0
        for s, ww in w.items():
            x = rets[s].iloc[i] if s in rets.columns else np.nan
            if pd.notna(x):
                r += ww * x
        nav.append(nav[-1] * (1 + r))

        # 每 REBAL 个交易日换一次
        if i % REBAL != 0:
            continue
        row = px.iloc[i]
        cand = row[(row >= LO) & (row <= HI)].dropna()
        if liq is not None:
            lq = liq.iloc[i]
            cand = cand[[s for s in cand.index if pd.notna(lq.get(s)) and lq.get(s) > 5e6]]
        if len(cand) < TOPN:
            continue
        pick = list(cand.sort_values().index[:TOPN])
        new_w = {s: 1.0 / TOPN for s in pick}
        turn = sum(abs(new_w.get(s, 0) - w.get(s, 0)) for s in set(list(new_w) + list(w))) / 2.0
        nav[-1] *= (1 - turn * COST)
        turnover_cost += turn * COST
        w = new_w
        n_reb += 1

    s = pd.Series(nav, index=dates)
    r = s.pct_change().dropna()
    n = (dates[-1] - dates[0]).days / 365.25
    cagr = s.iloc[-1] ** (1 / n) - 1
    dd = (s / s.cummax() - 1).min()
    y = r.groupby(r.index.year).apply(lambda x: (1 + x).prod() - 1)
    return dict(s=s, cagr=cagr, mdd=dd, sharpe=r.mean() / r.std() * np.sqrt(252),
                calmar=cagr / abs(dd) if dd else np.nan, yearly=y, n_reb=n_reb,
                cost=turnover_cost)


def main():
    px, am = load()
    print('转债 %d 只，区间 %s → %s' % (px.shape[1], px.index[0].date(), px.index[-1].date()))
    out = run(px, am)
    if not out:
        print('样本不足')
        return
    print('=' * 54)
    print('低价转债摊大饼（前 %d 只、%d 日一换、单边 %.1f%%）' % (TOPN, REBAL, COST * 100))
    print('  年化 %.2f%%   最大回撤 %.2f%%   卡玛 %.2f   夏普 %.2f   换手成本累计 %.1f%%'
          % (out['cagr'] * 100, out['mdd'] * 100, out['calmar'], out['sharpe'], out['cost'] * 100))
    print('  逐年：')
    for y, v in out['yearly'].items():
        print('    %d  %7.2f%%' % (y, v * 100))

    # 参照：转债 ETF
    p = os.path.join(BASE, 'data', 'SHSE_511380.csv')
    if os.path.exists(p):
        d = pd.read_csv(p).rename(columns={'date': 'eob'})
        d['eob'] = pd.to_datetime(d['eob'])
        d = d.set_index('eob').sort_index()['close'].astype(float)
        a, b = out['s'].index[0], out['s'].index[-1]
        d = d.loc[a:b]
        rr = d.pct_change().dropna()
        n = (d.index[-1] - d.index[0]).days / 365.25
        print('  同期转债ETF：年化 %.2f%%  回撤 %.2f%%'
              % (((d.iloc[-1] / d.iloc[0]) ** (1 / n) - 1) * 100,
                 ((d / d.cummax() - 1).min()) * 100))

    out['s'].to_csv(os.path.join(BASE, 'research_cb1_nav.csv'), header=['nav'])


if __name__ == '__main__':
    main()


