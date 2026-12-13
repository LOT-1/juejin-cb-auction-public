# coding=utf-8
"""走前验证（walk-forward）：把 2019-2022 当"选参数的那段"，2023 以后当"没看过的那段"。

目的不是再选一个更好的参数，而是回答一个问题：
**我们在前半段挑出来的东西，到后半段还成立吗？**
如果两段的排序不一致，说明过去的调参是在拟合噪声，应该停手；
如果一致，说明这套东西有可迁移的结构，可以按它的方向加注。

跑法：python walkforward.py
输出：desk/walkforward.json + 控制台表格
"""
import json
import os
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import backtest_v10 as bt          # noqa: E402
import strategy_v51 as S           # noqa: E402
from backtest_v3 import load_panel  # noqa: E402
from backtest_v26 import blend_multi  # noqa: E402
from backtest_v2 import COST        # noqa: E402
from backtest_v37 import stats      # noqa: E402
from audit_backtest import BAD, BROAD, START  # noqa: E402

SPLIT = pd.Timestamp('2023-01-01')


def build_pools():
    d = pd.read_csv(os.path.join(BASE, 'etf_universe.csv'))
    d = d[~d.sec_name.str.contains('联接|LOF|分级', na=False)]
    nm = dict(zip(d.symbol, d.sec_name))
    syms = [s for s in d.symbol if os.path.exists(os.path.join(BASE, 'data', '%s.csv' % s.replace('.', '_')))]
    panel = load_panel(list(dict.fromkeys(syms + list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])))
    amt = {}
    for s in syms:
        df = pd.read_csv(os.path.join(BASE, 'data', '%s.csv' % s.replace('.', '_')))
        amt[s] = float((pd.to_numeric(df.volume, errors='coerce') *
                        pd.to_numeric(df.close, errors='coerce')).tail(250).mean())
    am = pd.Series(amt)
    pool = [s for s in syms if am.get(s, 0) >= 1e7
            and not any(k in str(nm.get(s, '')) for k in BAD)
            and s in panel.columns and panel[s].notna().sum() > 400]
    narrow = [s for s in pool if not any(k in str(nm.get(s, '')) for k in BROAD)]
    return panel, narrow, pool


def seg(r, lo, hi):
    x = r[(r.index >= lo) & (r.index < hi)]
    if len(x) < 60:
        return None
    s = stats(x)
    return dict(cagr=s['cagr'] * 100, mdd=s['mdd'] * 100, calmar=s['cagr'] / abs(s['mdd']))


def run_one(panel, pools, prof_name, cw=None, vol=None, rank_mode='momentum', regime_weeks=None):
    prof = S.PROFILES[prof_name]
    cw = prof['core_w'] if cw is None else cw
    par = dict(S.sat_params(prof_name))
    if vol is not None:
        par['target_vol'] = vol
    if regime_weeks is not None:
        par['regime_weeks'] = regime_weeks
    par['rank_mode'] = rank_mode
    core = S.core_ret(panel.loc[START:], parts=prof['parts'], risk_ma=prof['risk_ma'],
                      gold_ma=S.GOLD_GATE_MA)
    out = {}
    for tag, u in pools.items():
        sat = bt.run2(panel.loc[START:], u, **par)['_ret']
        r = blend_multi([core, sat], [cw, 1 - cw], COST)
        out[tag] = dict(all=seg(r, START, '2100-01-01'),
                        ins=seg(r, START, SPLIT),
                        oos=seg(r, SPLIT, '2100-01-01'))
    return out


def main():
    panel, narrow, pool = build_pools()
    pools = {'现役': list(S.UNIVERSE), '窄基': narrow}

    cases = [
        ('01 现役配置(cw.30/vol.30)', '01进攻', dict()),
        ('01 cw.40', '01进攻', dict(cw=0.40)),
        ('01 cw.50', '01进攻', dict(cw=0.50)),
        ('01 vol.26', '01进攻', dict(vol=0.26)),
        ('01 vol.34', '01进攻', dict(vol=0.34)),
        ('01 rank=riskadj', '01进攻', dict(rank_mode='riskadj')),
        ('01 gate 39周', '01进攻', dict(regime_weeks=39)),
        ('02 现役配置(cw.60/vol.22)', '02稳健', dict()),
        ('02 vol.26', '02稳健', dict(vol=0.26)),
        ('02 cw.70', '02稳健', dict(cw=0.70)),
    ]

    rows = []
    for name, prof, kw in cases:
        res = run_one(panel, pools, prof, **kw)
        for tag, r in res.items():
            rows.append(dict(case=name, pool=tag,
                             ins_cagr=r['ins']['cagr'], ins_dd=r['ins']['mdd'], ins_cal=r['ins']['calmar'],
                             oos_cagr=r['oos']['cagr'], oos_dd=r['oos']['mdd'], oos_cal=r['oos']['calmar'],
                             all_cagr=r['all']['cagr'], all_dd=r['all']['mdd']))
        print('跑完', name)

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(BASE, 'walkforward.csv'), index=False, encoding='utf-8-sig')
    with open(os.path.join(BASE, 'walkforward.json'), 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)

    for tag in ('现役', '窄基'):
        sub = df[df.pool == tag].copy()
        print('\n=== %s ===' % tag)
        print('%-28s %18s %18s %10s' % ('配置', '2019-2022 年化/回撤', '2023-2026 年化/回撤', '卡玛变化'))
        for _, r in sub.iterrows():
            print('%-28s %8.2f%% / %7.2f%% %8.2f%% / %7.2f%% %10.2f→%.2f' % (
                r['case'], r['ins_cagr'], r['ins_dd'], r['oos_cagr'], r['oos_dd'],
                r['ins_cal'], r['oos_cal']))
    return df


if __name__ == '__main__':
    main()
