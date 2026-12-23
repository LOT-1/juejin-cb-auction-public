# coding=utf-8
"""v62: 01 宏观风险闸敏感性。现役 crash_dd=0.10、graded_band=0.02、e_floor=0。

当前 01 因沪深300 低于 52 周线且 60 日回撤超 10% 而 e=0（88% 国债）。
本脚本沿用 research_v52 的 10 只验证池与全开口径，测 crash_dd 放松与
e_floor 底仓对收益/回撤/夏普的影响；只做研究，不改生产。
"""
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


def run_cfg(panel, core, crash_dd, e_floor, graded_band=0.02):
    p = dict(S.sat_params('01进攻'))
    p.update(crash_dd=crash_dd, e_floor=e_floor, graded_band=graded_band)
    r = run2(panel, list(S.UNIVERSE), **p)
    acct = blend_multi([core, r['_ret']], [0.20, 0.80], COST)
    full = stats(acct)
    # 2023+ 是同一全样本的时间子样本，不是独立样本外；键名 oos 仅为兼容旧脚本保留。
    oos = stats(acct.loc['2023-01-01':])
    return dict(crash_dd=crash_dd, e_floor=e_floor, graded_band=graded_band,
                full=full, oos=oos, trades=r['trades'], sat_cagr=r['cagr'],
                sat_mdd=r['mdd'], sat_sharpe=r['sharpe'])


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    rows = []
    for crash in (0.10, 0.15, 0.20, None):
        for floor in (0.0, 0.10, 0.20, 0.30):
            row = run_cfg(panel, core, crash, floor)
            rows.append(row)
            f, o = row['full'], row['oos']
            print('crash=%-5s floor=%.2f | full %.2f%% %.2f%% %.2f | 2023+ %.2f%% %.2f%% %.2f | tr %s' % (
                str(crash), floor, f['cagr'] * 100, f['mdd'] * 100, f['sharpe'],
                o['cagr'] * 100, o['mdd'] * 100, o['sharpe'], row['trades']))
    out = os.path.join(BASE, 'research_v62.json')
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1, default=str)
    print('OUT', out)


if __name__ == '__main__':
    main()