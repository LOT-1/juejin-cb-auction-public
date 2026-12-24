# coding=utf-8
"""v63: 01 graded_band 与 e_floor 联合敏感性（crash_dd 固定 0.10）。"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from lab_v62_01_regime import run_cfg
from backtest_v3 import load_panel
import strategy_v51 as S


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]).loc[:S.RESEARCH_END]
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    rows = []
    for band in (0.01, 0.015, 0.02, 0.025, 0.03, 0.04, 0.05):
        for floor in (0.0, 0.10, 0.20):
            r = run_cfg(panel, core, 0.10, floor, graded_band=band)
            rows.append(r)
            # 键名 oos 沿用旧脚本，实际是 2023+ 子样本
            f, o = r['full'], r['oos']
            print('band=%.3f floor=%.2f | full %.2f%% %.2f%% %.2f | 2023+ %.2f%% %.2f%% %.2f | tr %s' % (
                band, floor, f['cagr'] * 100, f['mdd'] * 100, f['sharpe'],
                o['cagr'] * 100, o['mdd'] * 100, o['sharpe'], r['trades']))
    rows.sort(key=lambda x: -x['full']['sharpe'])
    with open(os.path.join(BASE, 'research_v63.json'), 'w', encoding='utf-8') as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1, default=str)
    print('TOP')
    for r in rows[:5]:
        f = r['full']
        print('%.3f %.2f -> %.2f%% %.2f%% %.2f' % (r['graded_band'], r['e_floor'],
              f['cagr'] * 100, f['mdd'] * 100, f['sharpe']))


if __name__ == '__main__':
    main()