# coding=utf-8
"""v64: 量化 01 入场确认 entry_up=4 在当前 10 只验证池上的贡献。"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v2 import COST
from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import blend_multi
from backtest_v37 import stats
import strategy_v51 as S


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]).loc[:S.RESEARCH_END]
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    rows = []
    for up in (0, 1, 2, 3, 4, 6):
        p = dict(S.sat_params('01进攻'))
        p['entry_up'] = up
        r = run2(panel, list(S.UNIVERSE), **p)
        acct = blend_multi([core, r['_ret']], [0.20, 0.80], COST)
        full = stats(acct)
        # 键名 oos 沿用旧脚本，实际是 2023+ 子样本
        oos = stats(acct.loc['2023-01-01':])
        rows.append(dict(entry_up=up, full=full, oos=oos, trades=r['trades']))
        print('entry_up=%d | full %.2f%% %.2f%% %.2f | 2023+ %.2f%% %.2f%% %.2f | tr %s' % (
            up, full['cagr'] * 100, full['mdd'] * 100, full['sharpe'],
            oos['cagr'] * 100, oos['mdd'] * 100, oos['sharpe'], r['trades']))
    with open(os.path.join(BASE, 'research_v64.json'), 'w', encoding='utf-8') as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1, default=str)


if __name__ == '__main__':
    main()