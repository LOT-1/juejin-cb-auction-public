# -*- coding: utf-8 -*-
"""书系策略第四轮：选股排序从“成交额最大”改为“相对强度最强”。"""
import json
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import research_books2 as R


def build():
    close, open_, high, low, amount, volume = R.load()
    ma50 = close.rolling(50).mean()
    ma200 = close.rolling(200).mean()
    high52 = high.rolling(250).max()
    vol20 = volume.rolling(20).mean()
    rs = close.pct_change(126)
    rs_rank = rs.rank(axis=1, pct=True)
    breakout20 = close > high.rolling(20).max().shift(1)
    breakout55 = close > high.rolling(55).max().shift(1)
    canslim = ((close > ma50) & (close > ma200) & (close / high52 >= 0.85)
               & (rs_rank >= 0.80) & breakout20 & (volume > vol20 * 1.5))
    turtle55 = breakout55 & (close > ma200)
    hs = pd.read_csv(os.path.join(R.BASE, 'desk', 'data', 'SHSE_510300.csv'),
                     parse_dates=['eob'], index_col='eob')['close'].sort_index().reindex(close.index).ffill()
    return dict(close=close, open=open_, high=high, low=low, amount=amount, volume=volume,
                ma50=ma50, canslim=canslim, turtle55=turtle55, rs=rs,
                gate_m=hs > hs.rolling(200).mean(), gate_m50=hs > hs.rolling(50).mean())


def main():
    d = build()
    cases = [
        ('CANSLIM_5_5_10_amount', d['canslim'], dict(maxpos=5, stop=0.05, target=0.25, maxhold=10,
                                                    exit_ma=d['ma50'], market_gate=d['gate_m'], rank=d['amount'])),
        ('CANSLIM_5_5_10_rs', d['canslim'], dict(maxpos=5, stop=0.05, target=0.25, maxhold=10,
                                                exit_ma=d['ma50'], market_gate=d['gate_m'], rank=d['rs'])),
        ('CANSLIM_3_5_10_rs', d['canslim'], dict(maxpos=3, stop=0.05, target=0.25, maxhold=10,
                                                exit_ma=d['ma50'], market_gate=d['gate_m'], rank=d['rs'])),
        ('CANSLIM_5_5_10_rs_M50', d['canslim'], dict(maxpos=5, stop=0.05, target=0.25, maxhold=10,
                                                    exit_ma=d['ma50'], market_gate=d['gate_m50'], rank=d['rs'])),
        ('TURTLE_5_8_40_amount', d['turtle55'], dict(maxpos=5, stop=0.08, target=0, maxhold=40,
                                                    exit_break=d['low'].rolling(20).min().shift(1),
                                                    market_gate=d['gate_m'], rank=d['amount'])),
        ('TURTLE_5_8_40_rs', d['turtle55'], dict(maxpos=5, stop=0.08, target=0, maxhold=40,
                                                exit_break=d['low'].rolling(20).min().shift(1),
                                                market_gate=d['gate_m'], rank=d['rs'])),
        ('TURTLE_5_5_40_rs', d['turtle55'], dict(maxpos=5, stop=0.05, target=0, maxhold=40,
                                                exit_break=d['low'].rolling(20).min().shift(1),
                                                market_gate=d['gate_m'], rank=d['rs'])),
        ('TURTLE_5_8_40_rs_M50', d['turtle55'], dict(maxpos=5, stop=0.08, target=0, maxhold=40,
                                                    exit_break=d['low'].rolling(20).min().shift(1),
                                                    market_gate=d['gate_m50'], rank=d['rs'])),
    ]
    out = {}
    for name, sig, kw in cases:
        r = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], sig, name, **kw)
        out[name] = {k: v for k, v in r.items() if k != 'eq_series'}
        print('%-26s CAGR %6.2f%% MDD %6.1f%% 夏普 %.2f 交易 %4d 胜率 %.1f%% 均收益 %+.2f%%' % (
            name, r['cagr'], r['mdd'], r['sharpe'], r['trades'], r['win'], r['avg']))
        rr = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], sig, name + '_oos',
                        start='2024-01-02', **kw)
        out[name]['oos'] = {k: v for k, v in rr.items() if k != 'eq_series'}
        print('   OOS CAGR %6.2f%% MDD %6.1f%% 夏普 %.2f 交易 %d' % (
            rr['cagr'], rr['mdd'], rr['sharpe'], rr['trades']))
    with open(os.path.join(R.BASE, 'strategies', 'books_research_rank.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
