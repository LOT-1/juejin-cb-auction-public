# coding=utf-8
"""v22.9 学习层回归：低波动只在已证明正期望时才能加权。

事故来自 2026-12-23 15:30：02 的 16 笔有效交易期望 -0.703%、盈亏比 0.287，
已实现波动 11.35%，旧规则却因“低波动<15%”乘以 1.10，把风险标量从 0.80
抬到 0.88、单票上限从 14.4% 抬到 15.84%。亏损/空仓带来的低波动不是低风险，
不能成为放杠杆的理由。
"""
from __future__ import print_function

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import evolution

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s  %s  %s' % ('PASS' if cond else 'FAIL', name, extra))


def state_from(rets):
    return {'trades': [{'ret': r, 'module': 'auction', 'date': '2026-12-%02d' % (i + 1)}
                       for i, r in enumerate(rets)]}


def main():
    print('\n[1] 强负期望（t<=-1.5）+ 低波动：按统计证据收紧，不得被低波抵消')
    strong = state_from([0.004, -0.015] * 8)   # 16 笔，期望 -0.55%，t 约 -2.2
    a = evolution.compute_account('02', strong, {'points': 10, 'drawdown': -0.02, 'vol': 0.11})
    check('强负期望低波 -> risk=0.70', abs(a['risk_scalar'] - 0.70) < 1e-9, a['risk_scalar'])
    check('强负期望低波 -> mode=defensive', a['mode'] == 'defensive', a['mode'])
    check('强负期望低波 -> 不出现“风险小幅上调”',
          not any('风险小幅上调' in n for n in a['notes']), a['notes'])
    check('强负期望低波 -> max_pos=4、max_w=0.126',
          a['max_pos'] == 4 and abs(a['max_w'] - 0.126) < 1e-9, (a['max_pos'], a['max_w']))
    check('summary 带 t_stat 且为负',
          a['overall'].get('t_stat', 0) <= -1.5, a['overall'].get('t_stat'))

    print('\n[1b] 弱负期望（t>-1.5）+ 低波动：仅按原规则 -20%')
    weak = state_from([0.01] * 6 + [-0.009] * 10)   # 期望约 -0.19%，t 约 -0.8
    w = evolution.compute_account('02', weak, {'points': 10, 'drawdown': -0.02, 'vol': 0.11})
    check('弱负期望低波 -> risk=0.80', abs(w['risk_scalar'] - 0.80) < 1e-9, w['risk_scalar'])
    check('弱负期望低波 -> mode=defensive', w['mode'] == 'defensive', w['mode'])
    check('弱负期望低波 -> 不触发 t 分级说明',
          not any('t=' in n for n in w['notes']), w['notes'])

    print('\n[2] 低波动但样本不足：不得上调')
    few = state_from([0.02] * 6)
    b = evolution.compute_account('02', few, {'points': 10, 'drawdown': 0.0, 'vol': 0.10})
    check('样本不足 -> risk=1.0', abs(b['risk_scalar'] - 1.0) < 1e-9, b['risk_scalar'])
    check('样本不足 -> 无低波加权', not any('低波' in n or '波动<15%' in n for n in b['notes']), b['notes'])

    print('\n[3] 正期望 + 低波动 + 盈亏比>=1：允许低波加权')
    pos = state_from([0.02] * 6 + [-0.01] * 6)  # 期望 +0.5%，PF=2，后验胜率<0.55
    c = evolution.compute_account('02', pos, {'points': 10, 'drawdown': 0.0, 'vol': 0.10})
    check('正期望低波 -> risk=1.10',
          abs(c['risk_scalar'] - 1.10) < 1e-9, c['risk_scalar'])
    check('正期望低波 -> 命中低波加权说明',
          any('滚动期望为正' in n for n in c['notes']), c['notes'])

    print('\n[4] 高波动：只降不升')
    d = evolution.compute_account('02', pos, {'points': 10, 'drawdown': 0.0, 'vol': 0.50})
    check('高波动 -> risk=0.85', abs(d['risk_scalar'] - 0.85) < 1e-9, d['risk_scalar'])
    check('高波动 -> 不叠加低波加权', not any('滚动期望为正' in n for n in d['notes']), d['notes'])

    print('\n[5] 静态接线：低波条件依赖正期望与达标样本')
    src = evolution.__file__
    txt = open(src, encoding='utf-8').read()
    check('低波加权要求 overall 样本数>=MIN_TRADES',
          "overall['n'] >= MIN_TRADES and overall['expectancy'] > 0" in txt)
    check('低波加权要求 profit_factor>=1.0',
          "overall['profit_factor'] >= 1.0" in txt)

    print('\n通过 %d，失败 %d' % (len(PASS), len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())