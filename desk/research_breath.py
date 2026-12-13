# coding=utf-8
"""全市场宽度择时：把「全 A 股站上 60 日线的比例」当成第二个信息源。

与已有的「候选池宽度」(16 只 ETF 里几只站上 60 日线) 不是一回事：
这个口径是 5000 多只个股，能看见指数看不见的"内部裂开"。
测四种接法：在指数档位上乘系数(0.3/0.5)、直接由宽度决定仓位、两者取更保守。

跑法：python research_breath.py
输出：desk/research_breath.json + 控制台表格
"""
import json
import os
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.join(os.path.dirname(BASE), 'data_all'))

import backtest_v10 as bt
import strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
from audit_backtest import START

SPLIT = pd.Timestamp('2023-01-01')
_BP = os.path.join(os.path.dirname(BASE), 'data_all', 'breadth.parquet')
BR = pd.read_parquet(_BP) if os.path.exists(_BP) else pd.DataFrame()


def seg(r, lo, hi):
    x = r[(r.index >= lo) & (r.index < hi)]
    if len(x) < 60:
        return dict(cagr=float('nan'), mdd=float('nan'), calmar=float('nan'))
    s = stats(x)
    return dict(cagr=s['cagr'] * 100, mdd=s['mdd'] * 100, calmar=s['cagr'] / abs(s['mdd']), sharpe=s['sharpe'])


def yearly(r):
    out = {}
    for y, g in r.groupby(r.index.year):
        out[str(y)] = round((1 + g).prod() - 1, 4) * 100
    return out


def one(panel, prof_name, cw, label, breath_col='b60', **eb):
    prof = S.PROFILES[prof_name]
    par = dict(S.sat_params(prof_name))
    par['ext_breath'] = BR[breath_col]
    par.update(eb)
    core = S.core_ret(panel.loc[START:], parts=prof['parts'], risk_ma=prof['risk_ma'],
                      gold_ma=S.GOLD_GATE_MA)
    sat = bt.run2(panel.loc[START:], list(S.UNIVERSE), **par)['_ret']
    r = blend_multi([core, sat], [cw, 1 - cw], COST)
    return dict(label=label, all=seg(r, START, '2100-01-01'), ins=seg(r, START, SPLIT),
                oos=seg(r, SPLIT, '2100-01-01'), yearly=yearly(r), _ret=r)


def main():
    syms = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]
    panel = load_panel(list(dict.fromkeys(syms)))
    rows = []
    for prof_name, cw in (('01进攻', 0.30), ('02稳健', 0.60)):
        cases = [
            ('基准', dict(eb_w=0.0)),
            ('宽度乘0.3', dict(eb_w=0.3, eb_mode='mult')),
            ('宽度乘0.5', dict(eb_w=0.5, eb_mode='mult')),
            ('宽度确定仓位', dict(eb_mode='driver')),
            ('两者取保守', dict(eb_mode='min')),
        ]
        for col in ('b60', 'b20'):
            for label, kw in cases:
                r = one(panel, prof_name, cw, '%s·%s' % (col, label), breath_col=col, **kw)
                r['profile'] = prof_name
                rows.append(r)
                print('%-10s %-14s 全期 %6.2f%%/%7.2f%%/%.2f   OOS %6.2f%%/%7.2f%%/%.2f' % (
                    prof_name, r['label'], r['all']['cagr'], r['all']['mdd'], r['all']['calmar'],
                    r['oos']['cagr'], r['oos']['mdd'], r['oos']['calmar']), flush=True)

    out = []
    for r in rows:
        out.append({k: v for k, v in r.items() if k != '_ret'})
    with open(os.path.join(BASE, 'research_breath.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    return out


if __name__ == '__main__':
    main()
