# coding=utf-8
"""核心腿宽度闸的稳健性扫描：阈值 0.20~0.50 每 0.025 一档，两个盘都跑，
把"年化/回撤/卡玛"和逐年收益摊开看，判断这是平台还是一个孤点。
"""
import os
import sys
import json

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import strategy_v51 as S
import backtest_v10 as bt
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from research_core_breath import core_variant, seg
from audit_backtest import START

SPLIT = pd.Timestamp('2023-01-01')


def yearly(r):
    return {str(y): round(((1 + g).prod() - 1) * 100, 2) for y, g in r.groupby(r.index.year)}


def main():
    syms = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]
    panel = load_panel(list(dict.fromkeys(syms)))
    out = []
    for prof_name, cw in (('01进攻', 0.30), ('02稳健', 0.60)):
        prof = S.PROFILES[prof_name]
        sat = bt.run2(panel.loc[START:], list(S.UNIVERSE), **dict(S.sat_params(prof_name)))['_ret']
        for mode in ('and', 'br'):
            for thr in [round(0.20 + 0.025 * i, 3) for i in range(17)]:
                core = core_variant(panel.loc[START:], prof['parts'], 200, mode, thr)
                r = blend_multi([core, sat], [cw, 1 - cw], COST)
                row = dict(profile=prof_name, mode=mode, thr=thr,
                           all=seg(r, START, '2100-01-01'), oos=seg(r, SPLIT, '2100-01-01'),
                           yearly=yearly(r))
                out.append(row)
                print('%-8s %-3s %.3f  全期 %6.2f%%/%7.2f%%/%.2f  OOS %6.2f%%/%7.2f%%/%.2f' % (
                    prof_name, mode, thr, row['all']['cagr'], row['all']['mdd'], row['all']['calmar'],
                    row['oos']['cagr'], row['oos']['mdd'], row['oos']['calmar']), flush=True)
    # 基准（纯 MA200）
    for prof_name, cw in (('01进攻', 0.30), ('02稳健', 0.60)):
        prof = S.PROFILES[prof_name]
        sat = bt.run2(panel.loc[START:], list(S.UNIVERSE), **dict(S.sat_params(prof_name)))['_ret']
        core = core_variant(panel.loc[START:], prof['parts'], 200, 'ma', 0)
        r = blend_multi([core, sat], [cw, 1 - cw], COST)
        out.append(dict(profile=prof_name, mode='ma', thr=0.0, all=seg(r, START, '2100-01-01'),
                        oos=seg(r, SPLIT, '2100-01-01'), yearly=yearly(r)))
    with open(os.path.join(BASE, 'sweep_core_breath.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
