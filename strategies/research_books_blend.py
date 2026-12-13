# -*- coding: utf-8 -*-
"""书系策略第五轮：快突破（CANSLIM）与慢趋势（海龟55）双引擎组合。"""
import json
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import research_books2 as R
import research_books_rank as K


def metrics(daily):
    eq = (1 + daily).cumprod()
    years = (daily.index[-1] - daily.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    mdd = float((eq / eq.cummax() - 1).min())
    shar = float(daily.mean() / daily.std() * (252 ** 0.5)) if daily.std() > 0 else 0
    return dict(cagr=cagr * 100, mdd=mdd * 100, sharpe=shar, total=(eq.iloc[-1] - 1) * 100)


def yearly(daily):
    return {str(y): round(float((1 + g).prod() - 1) * 100, 2) for y, g in daily.groupby(daily.index.year)}


def main():
    d = K.build()
    fast = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], d['canslim'],
                      'CANSLIM', maxpos=5, stop=0.05, target=0.25, maxhold=10,
                      exit_ma=d['ma50'], market_gate=d['gate_m'], rank=d['amount'])
    slow = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], d['turtle55'],
                      'TURTLE', maxpos=5, stop=0.08, target=0, maxhold=40,
                      exit_break=d['low'].rolling(20).min().shift(1), market_gate=d['gate_m'],
                      rank=d['amount'])
    rf = fast['eq_series'].pct_change().fillna(0)
    rs = slow['eq_series'].pct_change().fillna(0)
    out = {}
    for w in (0.4, 0.5, 0.6):
        name = '快%d_慢%d' % (round(w * 100), round((1 - w) * 100))
        daily = w * rf + (1 - w) * rs
        m = metrics(daily)
        out[name] = {**m, 'yearly': yearly(daily), 'corr': float(rf.corr(rs))}
        print('%-10s CAGR %6.2f%% MDD %6.1f%% 夏普 %.2f 总收益 %+.1f%%' % (
            name, m['cagr'], m['mdd'], m['sharpe'], m['total']))
        print('  年度', out[name]['yearly'])
    print('相关性 %.2f' % float(rf.corr(rs)))
    with open(os.path.join(R.BASE, 'strategies', 'books_research_blend.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
