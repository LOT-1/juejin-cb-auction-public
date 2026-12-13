# coding=utf-8
"""诚实口径（核心闸滞后 1 天）下的核心/卫星配比扫描。

前一轮发现：红利 200 日线闸在"同日决策"口径里是免费午餐，改成滞后 1 天后
反而拖累（02 盘 17.2%→13.3%）。既然闸拆掉了，核心仓位的比例就该重新定一次：
核心越低、卫星越多，收益越高、回撤越大，边界在哪要数据说话。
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
from audit_backtest import START
from research_gate_lag import core_ret, seg

SPLIT = pd.Timestamp('2023-01-01')


def main():
    p = load_panel(list(dict.fromkeys(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]))).loc[START:]
    out = []
    for prof_name in ('01进攻', '02稳健'):
        prof = S.PROFILES[prof_name]
        for vol in (0.22, 0.26, 0.30, 0.34):
            par = dict(S.sat_params(prof_name))
            par['target_vol'] = vol
            sat = bt.run2(p, list(S.UNIVERSE), **par)['_ret']
            core = core_ret(p, prof['parts'], 'none', 0, 0, 60)
            for cw in (0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.60):
                r = blend_multi([core, sat], [cw, 1 - cw], COST)
                row = dict(profile=prof_name, vol=vol, cw=cw,
                           all=seg(r, START, '2100-01-01'), oos=seg(r, SPLIT, '2100-01-01'))
                out.append(row)
                print('%-6s vol%.2f cw%.2f  全期 %6.2f%%/%7.2f%%/%.2f  OOS %6.2f%%/%7.2f%%/%.2f' % (
                    prof_name, vol, cw, row['all']['cagr'], row['all']['mdd'], row['all']['calmar'],
                    row['oos']['cagr'], row['oos']['mdd'], row['oos']['calmar']), flush=True)
    with open(os.path.join(BASE, 'sweep_cw_honest.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
