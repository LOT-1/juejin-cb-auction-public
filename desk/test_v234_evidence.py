# coding=utf-8
"""v23.4 回归：回测证据报告、前视抽检与核心闸成本因果性。"""
from __future__ import print_function

import io
import json
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import strategy_v51 as S
import backtest_evidence as E

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s  %s  %s' % ('PASS' if cond else 'FAIL', name, extra))


def synthetic_panel(n=320, seed=7):
    rng = np.random.RandomState(seed)
    idx = pd.bdate_range('2020-01-02', periods=n)
    data = {}
    for i, sym in enumerate((S.RISK, S.BOND, S.GOLD, 'A', 'B')):
        r = 0.0002 + 0.01 * rng.randn(n)
        data[sym] = 100.0 * np.exp(np.cumsum(r))
    return pd.DataFrame(data, index=idx)


def clean_run(panel):
    r = panel.pct_change().mean(axis=1).fillna(0.0)
    sig = {dt: {'A': 1.0} for dt in panel.index[::20]}
    return r, sig


def leaky_run(panel):
    r, sig = clean_run(panel)
    scale = 1.0 + 0.01 * float(panel.iloc[-1].mean())
    return r * scale, sig


def main():
    print('\n[1] 指纹与序列比较')
    obj = {'b': 2, 'a': [1.0, 2.0]}
    check('canonical json hash deterministic',
          E.sha256_json(obj) == E.sha256_json({'a': [1.0, 2.0], 'b': 2}))
    s = pd.Series([1.0, 2.0, 3.0], index=pd.date_range('2024-01-01', periods=3))
    check('same series diff zero', E.compare_series(s, s)['max_abs_diff'] == 0.0)
    t = s.copy()
    t.iloc[1] += 0.01
    check('changed series detects diff',
          E.compare_series(s, t)['max_abs_diff'] > 0.009)
    sig = {s.index[0]: {'A': 1.0}, s.index[1]: {'B': 0.5}}
    check('signal digest respects cutoff',
          E.signal_digest(sig, cutoff=s.index[0]) != E.signal_digest(sig))

    print('\n[2] 截断与未来扰动抽检能抓出前视')
    panel = synthetic_panel()
    cutoff = panel.index[220].strftime('%Y-%m-%d')
    ok = E._probe_one(panel, clean_run, cutoff, perturb=False)
    check('clean run passes truncation probe', ok['pass'], ok['max_abs_diff'])
    bad = E._probe_one(panel, leaky_run, cutoff, perturb=False)
    check('leaky run fails truncation probe', not bad['pass'], bad['max_abs_diff'])
    bad2 = E._probe_one(panel, leaky_run, cutoff, perturb=True)
    check('leaky run fails perturbation probe', not bad2['pass'], bad2['max_abs_diff'])

    print('\n[3] core_ret 的闸门成本必须只依赖截点之前的信息')
    idx = pd.bdate_range('2020-01-02', periods=240)
    gold = 100.0 + 8.0 * np.sin(np.arange(len(idx)) / 6.0) + np.arange(len(idx)) * 0.02
    panel2 = pd.DataFrame({
        S.RISK: 100.0 + np.arange(len(idx)) * 0.05,
        S.BOND: np.full(len(idx), 100.0),
        S.GOLD: gold,
    }, index=idx)
    cut = idx[160]
    old_cost = S.COST
    S.COST = 0.0012
    try:
        full = S.core_ret(panel2, parts=(0.60, 0.25, 0.15), risk_ma=20, gold_ma=10)
        trunc = S.core_ret(panel2.loc[:cut], parts=(0.60, 0.25, 0.15),
                           risk_ma=20, gold_ma=10)
        S.COST = 0.0
        free = S.core_ret(panel2, parts=(0.60, 0.25, 0.15), risk_ma=20, gold_ma=10)
    finally:
        S.COST = old_cost
    diff = E.compare_series(full, trunc, cutoff=cut)
    check('core returns up to cutoff unchanged after truncation',
          diff['max_abs_diff'] is not None and diff['max_abs_diff'] < 1e-12,
          diff['max_abs_diff'])
    on = (panel2[S.RISK] > panel2[S.RISK].rolling(20).mean()).astype(float).shift(1).fillna(0)
    g = (panel2[S.GOLD] > panel2[S.GOLD].rolling(10).mean()).astype(float).shift(1).fillna(0)
    expected = ((on.diff().abs() > 0.5).sum() * 0.60 +
                (g.diff().abs() > 0.5).sum() * 0.15) * 0.0012
    check('core cost equals flip count times one-way rate',
          abs((free - full).sum() - expected) < 1e-12,
          (free - full).sum() - expected)

    print('\n[4] 证据报告锁定')
    path = os.path.join(BASE, 'research_v52_evidence.json')
    raw = io.open(path, encoding='utf-8').read()
    rep = json.loads(raw)
    check('schema', rep.get('schema') == E.SCHEMA, rep.get('schema'))
    check('baseline reproduced', rep['baseline']['within_tolerance'] is True,
          rep['baseline']['abs_diff'])
    for kind in ('truncation', 'perturbation'):
        rows = rep['probes'][kind]
        check('%s probes all pass' % kind, len(rows) == 3 and all(r['pass'] for r in rows),
              sum(1 for r in rows if r['pass']))
    check('report has no local drive path', 'C:\\\\' not in raw and 'C:/' not in raw)

    print('\n共 %d 项，通过 %d，失败 %d' % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == '__main__':
    main()