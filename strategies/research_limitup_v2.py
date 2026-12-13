# -*- coding: utf-8 -*-
"""打板策略第二轮参数研究：1-3 板、持有 1/2/3 日、成交额门槛。

只做日线近似，不模拟封单排队；目的是看参数方向，不是承诺收益。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'strategies'))
from research_limitup import load, backtest  # noqa: E402


CONFIGS = [
    dict(name='base_1-2_h1_m4', min_streak=1, max_streak=2, hold=1, maxpos=4, amt_min=1e8),
    dict(name='1-3_h1_m4', min_streak=1, max_streak=3, hold=1, maxpos=4, amt_min=1e8),
    dict(name='1-3_h2_m4', min_streak=1, max_streak=3, hold=2, maxpos=4, amt_min=1e8),
    dict(name='1-3_h3_m4', min_streak=1, max_streak=3, hold=3, maxpos=4, amt_min=1e8),
    dict(name='1-2_h2_m4', min_streak=1, max_streak=2, hold=2, maxpos=4, amt_min=1e8),
    dict(name='2-3_h1_m4', min_streak=2, max_streak=3, hold=1, maxpos=4, amt_min=1e8),
    dict(name='1-3_h1_m5', min_streak=1, max_streak=3, hold=1, maxpos=5, amt_min=1e8),
    dict(name='1-3_h1_m4_amt2', min_streak=1, max_streak=3, hold=1, maxpos=4, amt_min=2e8),
]


def main():
    close, amount, names = load()
    print('data', close.shape, close.index.min(), close.index.max(), flush=True)
    out = []
    for cfg in CONFIGS:
        name = cfg.pop('name')
        s = backtest(close, amount, **cfg)
        s['name'] = name
        s.update(cfg)
        s['oos'] = backtest(close, amount, start='2024-01-01', **cfg)
        out.append(s)
        print('%-18s CAGR %6.1f%% MDD %6.1f%% 胜率 %5.1f%% 均 %5.2f%% 交易 %5d | OOS CAGR %6.1f%% MDD %6.1f%%' % (
            name, s['cagr'], s['mdd'], s['win'], s['avg'], s['trades'],
            s['oos']['cagr'], s['oos']['mdd']), flush=True)
    path = os.path.join(BASE, 'strategies', 'limitup_research_v2.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
    print('written', path, flush=True)


if __name__ == '__main__':
    main()
