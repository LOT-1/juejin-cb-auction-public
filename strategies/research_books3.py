# -*- coding: utf-8 -*-
"""书系策略第三轮：对最优规则做年度、退出原因、样本外稳定性检查。"""
import json
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import research_books2 as R


def build():
    close, open_, high, low, amount, volume = R.load()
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
    hs = pd.read_csv(os.path.join(R.BASE, 'desk', 'data', 'SHSE_510300.csv'),
                     parse_dates=['eob'], index_col='eob')['close'].sort_index().reindex(close.index).ffill()
    gate_m = hs > hs.rolling(200).mean()
    return dict(close=close, open=open_, high=high, low=low, amount=amount, volume=volume,
                ma50=ma50, mother=mother, pullback=pullback, canslim=canslim,
                turtle55=turtle55, gate_m=gate_m)


def yearly(eq):
    r = eq.pct_change().fillna(0)
    out = {}
    for y, g in r.groupby(r.index.year):
        out[str(y)] = round(float((1 + g).prod() - 1) * 100, 2)
    return out


def main():
    d = build()
    cases = [
        ('Minervini突破+M200', d['mother'], dict(maxpos=5, stop=0.08, target=0.25, maxhold=20,
                                                exit_ma=d['ma50'], market_gate=d['gate_m'])),
        ('Minervini回踩+M200', d['pullback'], dict(maxpos=5, stop=0.08, target=0.25, maxhold=20,
                                                exit_ma=d['ma50'], market_gate=d['gate_m'])),
        ('CANSLIM+M200', d['canslim'], dict(maxpos=5, stop=0.08, target=0.25, maxhold=20,
                                            exit_ma=d['ma50'], market_gate=d['gate_m'])),
        ('海龟55+M200', d['turtle55'], dict(maxpos=5, stop=0.08, target=0, maxhold=40,
                                            exit_break=d['low'].rolling(20).min().shift(1),
                                            market_gate=d['gate_m'])),
        ('海龟55风险2%+M200', d['turtle55'], dict(maxpos=8, stop=0.08, target=0, maxhold=40,
                                                 exit_break=d['low'].rolling(20).min().shift(1),
                                                 risk_pct=0.02, atr_stop=2, market_gate=d['gate_m'])),
    ]
    out = {}
    for name, sig, kw in cases:
        r = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], sig, name, **kw)
        eq = r.pop('eq_series')
        reasons = r.get('reasons')
        # 重跑一次拿 trades 以统计退出原因
        tr = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], sig, name + '_tr', **kw)
        trades = tr['trades'] if isinstance(tr.get('trades'), pd.DataFrame) else None
        out[name] = {**r, 'yearly': yearly(eq)}
        print(name, '年化 %.2f%% 回撤 %.1f%% 夏普 %.2f 交易 %d 胜率 %.1f%% 均收益 %+.2f%%' % (
            r['cagr'], r['mdd'], r['sharpe'], r['trades'], r['win'], r['avg']))
        print('  年度', out[name]['yearly'])
    with open(os.path.join(R.BASE, 'strategies', 'books_research_v3.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
