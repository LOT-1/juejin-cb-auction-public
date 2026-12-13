# coding=utf-8
"""核心腿趋势闸的"前视偏差"体检：所有闸统一滞后 1 天（今天开盘前只知道昨天收盘）。

发现的动机：strategy_v51.core_ret 里 `on = 收盘 > 均线` 当天就用当天收盘算仓位，
等于在收盘前就决定当天该拿什么，回测里白拿了一天的信息。改成滞后 1 天后，
02 盘的核心闸从 +21.3% 掉到 +14.6%，说明"免费的闸"其实不免费。

本脚本把三种闸（红利自身 200 日线、黄金 60 日线、全市场宽度）在滞后 1 天口径下
做组合，看哪一个组合在诚实口径下最好。
"""
import os
import sys
import json

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import strategy_v51 as S          # noqa: E402
import backtest_v10 as bt         # noqa: E402
from backtest_v3 import load_panel  # noqa: E402
from backtest_v26 import blend_multi  # noqa: E402
from backtest_v2 import COST      # noqa: E402
from audit_backtest import START  # noqa: E402
from backtest_v37 import stats    # noqa: E402

SPLIT = pd.Timestamp('2023-01-01')
BR = pd.read_parquet(os.path.join(os.path.dirname(BASE), 'data_all', 'breadth.parquet'))['b60']


def seg(r, lo, hi):
    x = r[(r.index >= lo) & (r.index < hi)]
    if len(x) < 60:
        return dict(cagr=float('nan'), mdd=float('nan'), calmar=float('nan'))
    s = stats(x)
    return dict(cagr=s['cagr'] * 100, mdd=s['mdd'] * 100, calmar=s['cagr'] / abs(s['mdd']),
                sharpe=s['sharpe'])


def gate(cond, lag=1):
    return cond.astype(float).shift(lag).fillna(0).astype(bool)


def core_ret(panel, parts, mode='none', thr=0.35, rma=200, gma=60, lag=1):
    rr = panel[S.RISK].pct_change()
    rb = panel[S.BOND].pct_change()
    rg = panel[S.GOLD].pct_change()
    br = BR.reindex(panel.index).ffill()
    on_ma = gate(panel[S.RISK] > panel[S.RISK].rolling(rma).mean(), lag) if rma else pd.Series(True, index=panel.index)
    on_br = gate(br > thr, lag)
    if mode == 'none':
        on = pd.Series(True, index=panel.index)
    elif mode == 'br':
        on = on_br
    elif mode == 'ma':
        on = on_ma
    elif mode == 'and':
        on = on_ma & on_br
    elif mode == 'or':
        on = on_ma | on_br
    else:
        raise ValueError(mode)
    g = gate(panel[S.GOLD] > panel[S.GOLD].rolling(gma).mean(), lag) if gma else pd.Series(True, index=panel.index)
    return (parts[0] * rr.where(on, rb) + parts[1] * rb + parts[2] * rg.where(g, rb)).dropna()


def main():
    p = load_panel(list(dict.fromkeys(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]))).loc[START:]
    out = []
    cases = [
        ('双闸全关', 'none', 0, 0, 0),
        ('只留黄金闸', 'none', 0, 0, 60),
        ('只留红利闸', 'ma', 0, 200, 0),
        ('现役口径(全滞后1)', 'ma', 0, 200, 60),
        ('红利+宽度.30', 'and', .30, 200, 60),
        ('红利+宽度.35', 'and', .35, 200, 60),
        ('红利+宽度.40', 'and', .40, 200, 60),
        ('只用宽度.30', 'br', .30, 0, 0),
        ('只用宽度.35', 'br', .35, 0, 0),
        ('红利或宽度.30', 'or', .30, 200, 60),
    ]
    for prof_name, cw in (('01进攻', 0.30), ('02稳健', 0.60)):
        prof = S.PROFILES[prof_name]
        sat = bt.run2(p, list(S.UNIVERSE), **dict(S.sat_params(prof_name)))['_ret']
        for tag, mode, thr, rma, gma in cases:
            c = core_ret(p, prof['parts'], mode, thr, rma, gma)
            r = blend_multi([c, sat], [cw, 1 - cw], COST)
            row = dict(profile=prof_name, case=tag, all=seg(r, START, '2100-01-01'),
                       ins=seg(r, START, SPLIT), oos=seg(r, SPLIT, '2100-01-01'))
            out.append(row)
            print('%-6s %-18s 全期 %6.2f%%/%7.2f%%/%.2f  OOS %6.2f%%/%7.2f%%/%.2f' % (
                prof_name, tag, row['all']['cagr'], row['all']['mdd'], row['all']['calmar'],
                row['oos']['cagr'], row['oos']['mdd'], row['oos']['calmar']), flush=True)
    with open(os.path.join(BASE, 'gate_lag.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
