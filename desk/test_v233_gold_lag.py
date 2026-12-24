# coding=utf-8
"""v23.2.1 回归：01 核心黄金 60 日闸必须滞后 1 日，禁止同日收盘前视。

旧写法用当天收盘价与当天均线比较，并于当天收益上生效；回测里等于在
收盘前知道当天收盘价。修正后 g 先 shift(1)，当天只能使用昨天收盘。
"""
from __future__ import print_function

import json
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import strategy_v51 as S

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s  %s  %s' % ('PASS' if cond else 'FAIL', name, extra))


def main():
    print('\n[1] 黄金闸滞后一日，不能看见当天收盘')
    n = 62
    idx = pd.bdate_range('2024-01-01', periods=n)
    risk = pd.Series(100.0, index=idx)
    bond = pd.Series(100.0, index=idx)
    gold = pd.Series(100.0, index=idx)
    # 第 49~59 日缓慢走低，第 60 日跳升至 120：当天收盘站上 10 日均线，
    # 但前一日收盘仍在均线下方。滞后闸当天应关闭，把收益换成国债（0）。
    gold.iloc[49:60] = np.linspace(98.0, 80.0, 11)
    gold.iloc[60] = 120.0
    gold.iloc[61] = 132.0
    panel = pd.DataFrame({S.RISK: risk, S.BOND: bond, S.GOLD: gold})
    old_cost = S.COST
    S.COST = 0.0
    try:
        core = S.core_ret(panel, parts=(0.0, 0.0, 1.0), risk_ma=0, gold_ma=10)
    finally:
        S.COST = old_cost
    t0, t1 = idx[60], idx[61]
    check('第60日黄金跳升被滞后闸挡掉', abs(core.loc[t0]) < 1e-12, core.loc[t0])
    check('第61日按前一日信号开闸吃到黄金收益', abs(core.loc[t1] - 0.10) < 1e-12,
          core.loc[t1])

    print('\n[1b] 红利风险闸同样滞后一日，不能看见当天收盘')
    risk2 = pd.Series(100.0, index=idx)
    bond2 = pd.Series(100.0, index=idx)
    gold2 = pd.Series(100.0, index=idx)
    risk2.iloc[60] = 120.0
    risk2.iloc[61] = 132.0
    panel2 = pd.DataFrame({S.RISK: risk2, S.BOND: bond2, S.GOLD: gold2})
    S.COST = 0.0
    try:
        core2 = S.core_ret(panel2, parts=(1.0, 0.0, 0.0), risk_ma=10, gold_ma=10)
    finally:
        S.COST = old_cost
    check('第60日红利跳升被滞后闸挡掉', abs(core2.loc[t0]) < 1e-12, core2.loc[t0])
    check('第61日按前一日信号开闸吃到红利收益', abs(core2.loc[t1] - 0.10) < 1e-12,
          core2.loc[t1])

    print('\n[2] 源码口径锁定')
    src = open(os.path.join(BASE, 'strategy_v51.py'), encoding='utf-8').read()
    check('黄金闸 shift(1) 在位',
          'rolling(gold_ma).mean()).astype(float).shift(1).fillna(0)' in src)
    check('红利风险闸 shift(1) 在位',
          'rolling(risk_ma).mean()).astype(float).shift(1).fillna(0)' in src)
    check('GOLD_GATE_MA=60', S.GOLD_GATE_MA == 60, S.GOLD_GATE_MA)

    print('\n[3] research_v52 现役档读数与修正口径一致')
    p = os.path.join(BASE, 'research_v52.json')
    with open(p, encoding='utf-8') as fh:
        d = json.load(fh)['01-cw0.20']['full']
    check('CAGR=25.34%', abs(d['cagr'] - 0.253414170203218) < 1e-10, d['cagr'])
    check('MDD=-10.51%', abs(d['mdd'] + 0.10508639686240806) < 1e-10, d['mdd'])
    check('Sharpe=1.63', abs(d['sharpe'] - 1.6272021544396593) < 1e-10, d['sharpe'])

    print('\n共 %d 项，通过 %d，失败 %d' % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == '__main__':
    main()