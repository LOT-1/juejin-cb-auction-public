# coding=utf-8
"""核心腿的择时：把「红利低波」的 200 日线闸，换成/叠加全市场宽度。

核心占 01 盘 30%、02 盘 60%，是收益的地板。地板什么时候该收起来，
直接影响整体。原来只看红利自己的一根 200 日线；换成"全市场宽度"
是另一种信息：红利在跌，但如果全市场都在跌，那可能是系统性风险，
不是红利这个因子的问题。
"""
import json
import os
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import strategy_v51 as S
import backtest_v10 as bt
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
from audit_backtest import START

SPLIT = pd.Timestamp('2023-01-01')
BR = pd.read_parquet(os.path.join(os.path.dirname(BASE), 'data_all', 'breadth.parquet'))


def seg(r, lo, hi):
    x = r[(r.index >= lo) & (r.index < hi)]
    if len(x) < 60:
        return dict(cagr=float('nan'), mdd=float('nan'), calmar=float('nan'))
    s = stats(x)
    return dict(cagr=s['cagr'] * 100, mdd=s['mdd'] * 100, calmar=s['cagr'] / abs(s['mdd']))


def core_variant(panel, parts, risk_ma, mode, thr=0.35, col='b60'):
    r_risk = panel[S.RISK].pct_change()
    r_bond = panel[S.BOND].pct_change()
    r_gold = panel[S.GOLD].pct_change()
    br = BR[col].reindex(panel.index).ffill()

    on_ma = (panel[S.RISK] > panel[S.RISK].rolling(risk_ma).mean()) if risk_ma else pd.Series(True, index=panel.index)
    on_br = (br > thr)

    if mode == 'ma':
        on = on_ma
    elif mode == 'br':
        on = on_br
    elif mode == 'and':       # 两个都要过：更保守，等到"红利自己站上 200 日线 且 市场宽度 > 阈值"
        on = on_ma & on_br
    elif mode == 'or':        # 任一过就上：更宽松
        on = on_ma | on_br
    else:
        raise ValueError(mode)

    on = on.astype(float).fillna(0.0)
    flips = int((on.diff().abs() > 0.5).sum())
    r_risk_g = r_risk.where(on > 0.5, r_bond.fillna(0.0))

    g = (panel[S.GOLD] > panel[S.GOLD].rolling(S.GOLD_GATE_MA).mean()).astype(float).fillna(0.0)
    flips += int((g.diff().abs() > 0.5).sum())
    r_gold_g = r_gold.where(g > 0.5, r_bond.fillna(0.0))

    ret = parts[0] * r_risk_g + parts[1] * r_bond + parts[2] * r_gold_g
    ret = ret.dropna()
    cost = (flips * COST * (parts[0] + parts[2])) / len(ret)
    return ret - cost


def main():
    syms = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]
    panel = load_panel(list(dict.fromkeys(syms)))
    rows = []
    for prof_name, cw in (('01进攻', 0.30), ('02稳健', 0.60)):
        prof = S.PROFILES[prof_name]
        par = dict(S.sat_params(prof_name))
        sat = bt.run2(panel.loc[START:], list(S.UNIVERSE), **par)['_ret']
        for mode, thr in (('ma', 0), ('br', 0.30), ('br', 0.35), ('br', 0.40),
                          ('and', 0.30), ('or', 0.40), ('and', 0.35)):
            core = core_variant(panel.loc[START:], prof['parts'], 200, mode, thr)
            r = blend_multi([core, sat], [cw, 1 - cw], COST)
            row = dict(profile=prof_name, mode=mode, thr=thr,
                       all=seg(r, START, '2100-01-01'), ins=seg(r, START, SPLIT),
                       oos=seg(r, SPLIT, '2100-01-01'))
            rows.append(row)
            print('%-8s %-4s thr=%.2f  全期 %6.2f%%/%7.2f%%/%.2f  OOS %6.2f%%/%7.2f%%/%.2f' % (
                prof_name, mode, thr, row['all']['cagr'], row['all']['mdd'], row['all']['calmar'],
                row['oos']['cagr'], row['oos']['mdd'], row['oos']['calmar']), flush=True)
    with open(os.path.join(BASE, 'research_core_breath.json'), 'w', encoding='utf-8') as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
