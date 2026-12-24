# coding=utf-8
"""v61: 核对 01 现役实际 UNIVERSE(14只) 与 research_v52 验证池(10只) 的差异。

research_v52 的 01-cw0.20 结果使用 strategy_v51.UNIVERSE(10只)：
  510500, 159915, 588000, 512880, 512480, 515030, 513050, 159920, 512690, 512010。
live main.py 当前写的是 14 只，额外包含 510300(基准)、512100、513100、510880。
本脚本用同一全开口径重算不同池子，确认差异是否显著。
"""
import os
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v2 import COST
from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import blend_multi
from backtest_v37 import stats
from research_v44 import windows
import strategy_v51 as S

BENCH = 'SHSE.510300'
EXTRA = ['SHSE.512100', 'SHSE.513100', 'SHSE.510880']
LIVE14 = [BENCH] + list(S.UNIVERSE) + EXTRA

POOLS = [
    ('v10 validated', list(S.UNIVERSE)),
    ('live14', LIVE14),
    ('12: drop 510300+510880', [s for s in LIVE14 if s not in ('SHSE.510300', 'SHSE.510880')]),
    ('11: drop 510300/510880/513100', [s for s in LIVE14 if s not in ('SHSE.510300', 'SHSE.510880', 'SHSE.513100')]),
    ('10: drop all 4', [s for s in LIVE14 if s not in ('SHSE.510300', 'SHSE.510880', 'SHSE.513100', 'SHSE.512100')]),
]


def fmt(s):
    return 'CAGR %6.2f%%  MDD %6.2f%%  Sharpe %5.2f' % (
        s['cagr'] * 100, s['mdd'] * 100, s['sharpe'])


def main():
    all_syms = sorted(set(sum([p[1] for p in POOLS], []) + [BENCH, S.RISK, S.BOND, S.GOLD]))
    panel = load_panel(all_syms).loc[:S.RESEARCH_END]
    c3 = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    out = {}
    for name, uni in POOLS:
        r = run2(panel, uni, **S.sat_params('01进攻'))
        acct = blend_multi([c3, r['_ret']], [0.20, 0.80], COST)
        full = stats(acct)
        seg = {}
        for a, b in windows():
            x = acct.loc[a:b]
            seg['%s~%s' % (a, b)] = (stats(x)['cagr'] * 100 if len(x) > 40 else None)
        # 键名 oos 沿用旧脚本，实际是 2023+ 子样本
        oos = stats(acct.loc['2023-01-01':])
        out[name] = dict(full=full, wins=seg, oos=oos, sat=dict(
            cagr=r['cagr'], mdd=r['mdd'], sharpe=r['sharpe'], trades=r['trades'],
            holdings=r.get('holdings')))
        print('\n%-28s %s' % (name, fmt(full)))
        print('  2023+子样本（非独立OOS）: %s' % fmt(oos))
        print('  windows: ' + ' | '.join('%s %.1f%%' % (k, v) for k, v in seg.items() if v is not None))
        print('  satellite: CAGR %.2f%% MDD %.2f%% Sharpe %.2f trades %s' % (
            r['cagr'] * 100, r['mdd'] * 100, r['sharpe'], r['trades']))
    import json
    with open(os.path.join(BASE, 'research_v61.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
    print('\nOUT research_v61.json')


if __name__ == '__main__':
    main()