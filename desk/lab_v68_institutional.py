# coding=utf-8
"""v68：机构级最小能力栈的公开数据复核。

只使用公开仓内的 ETF 日线，复核 01 组合的衰减监控与 10 只卫星 ETF 的
组合层风险；容量模块需要逐笔成交流水，公开快照没有，保留为待接入项。
不修改 01/02 的生产逻辑、参数、账户、TAG、状态文件或调度。
"""
from __future__ import print_function

import argparse
import io
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import backtest_evidence as BE
import institutional_gate as GATE
import institutional_monitor as MON
import institutional_risk as RISK
import strategy_v51 as S

OUT = os.path.join(HERE, 'research_v68_institutional.json')


def _f(x):
    try:
        v = float(x)
    except Exception:
        return None
    if not np.isfinite(v):
        return None
    return round(v, 6)


def _pick(d, keys):
    return {k: (_f(d.get(k)) if isinstance(d.get(k), (int, float, np.floating)) else d.get(k))
            for k in keys}


def main():
    ap = argparse.ArgumentParser(description='v68 机构级最小能力栈公开数据复核')
    ap.add_argument('--data-dir', default=HERE, help='ETF 日线目录（含 SHSE_*.csv）')
    args = ap.parse_args()
    need = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]
    panel = BE.load_close_panel(need, cutoff=S.RESEARCH_END, data_dir=args.data_dir)

    acct, _ = BE.run_01_panel(panel)
    acct = pd.Series(acct, dtype=float).dropna()
    bench = panel[S.BENCH].pct_change().reindex(acct.index)
    corr = _f(acct.corr(bench))
    am = MON.build_report(pd.DataFrame({'01_acct': acct}), window=120, dd_limit=-0.12)
    s = am['sleeves']['01_acct']

    cols = [c for c in S.UNIVERSE if c in panel.columns]
    px = panel[cols].dropna(how='all').ffill()
    ret = px.pct_change().dropna(how='all').dropna()
    weights = [1.0 / len(ret.columns)] * len(ret.columns)
    pr = RISK.build_report(ret, weights=weights, target_vol=0.15, max_leverage=1.0)
    rp_w = dict(zip(pr['meta']['sleeves'], pr['risk_parity']['weights']))
    pct = pr['current']['risk']['pct']
    stress = pr['stress']
    avg_corr = _f(pr['average_pairwise_correlation'])
    n_assets = len(ret.columns)
    ind_bets = None if avg_corr is None else n_assets / (1.0 + (n_assets - 1.0) * avg_corr)

    gate = GATE.self_test()
    gate_brief = {k: {
        'gate': v['gate'], 'pbo': _f(v['pbo']), 'dsr': _f(v['dsr']),
        'clustered_t': _f(v['clustered_t']),
        'bootstrap_ci': [round(v['bootstrap_ci']['lo'], 6), round(v['bootstrap_ci']['hi'], 6)],
        'reasons': v['reasons'],
    } for k, v in gate.items()}

    out = {
        'schema': 'juejin-institutional-stack-v1',
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'scope': 'research only; no production change',
        'evidence_grade': 'B',
        'meta': {
            'cutoff': S.RESEARCH_END,
            'data_end': acct.index[-1].strftime('%Y-%m-%d'),
            'data_note': '公开 ETF 快照最后交易日截至 %s，低于研究锁定日 %s；'
                         '衰减与风险读数是公开快照口径。' % (
                             acct.index[-1].strftime('%Y-%m-%d'), S.RESEARCH_END),
        },
        'portfolio_risk': {
            'sample': [pr['meta']['start'], pr['meta']['end'], pr['meta']['n_days']],
            'n_assets': len(ret.columns),
            'sleeves': pr['meta']['sleeves'],
            'average_pairwise_correlation': avg_corr,
            'independent_bets': _f(ind_bets),
            'equal_weight_metrics': _pick(pr['metrics']['portfolio_current'],
                                          ['n', 'ann_vol', 'cagr', 'sharpe', 'max_drawdown']),
            'risk_parity_metrics': _pick(pr['metrics']['portfolio_risk_parity'],
                                         ['n', 'ann_vol', 'cagr', 'sharpe', 'max_drawdown']),
            'risk_parity_weights': {k: _f(v) for k, v in rp_w.items()},
            'equal_weight_risk_pct': {'min': _f(min(pct)), 'max': _f(max(pct))},
            'vol_target': {k: _f(pr['current']['vol_target'][k])
                           for k in ('ex_ante_vol', 'gross_exposure', 'cash_weight')},
            'stress': {
                'worst_1d': stress.get('worst_1d'),
                'worst_20d': stress.get('worst_20d'),
                'effective_holdings_hhi': _f(stress.get('effective_n')),
            },
        },
        'alpha_monitor_01': {
            'sample': [acct.index[0].strftime('%Y-%m-%d'), acct.index[-1].strftime('%Y-%m-%d'), int(len(acct))],
            'window': 120,
            'rolling_sharpe': _f(s.get('rolling_sharpe')),
            'rolling_t': _f(s.get('rolling_t')),
            'current_drawdown': _f(s.get('current_drawdown')),
            'max_drawdown': _f(s.get('max_drawdown')),
            'return_20d': _f(s.get('return_20d')),
            'return_60d': _f(s.get('return_60d')),
            'correlation_to_bench': corr,
            'warnings': s.get('warnings', []),
        },
        'research_gate_self_test': gate_brief,
        'capacity': {
            'status': 'not_run',
            'reason': '公开快照不含逐笔成交流水；容量校准需在部署机用实盘成交补齐。',
        },
        'limitations': [
            '01 日收益为公开快照重算，数据止于 2026-12-04，低于基线锁定日 2026-12-18。',
            '组合风险演示使用 10 只卫星 ETF 等权，不代表现役 01 的实际持仓与动态权重。',
            '容量与衰减结论需以真实成交流水和现役净值复核；本文件不构成生产变更依据。',
        ],
    }
    with io.open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
        f.write('\n')
    print(json.dumps({
        'out': OUT,
        'portfolio': out['portfolio_risk']['equal_weight_metrics'],
        'rp': out['portfolio_risk']['risk_parity_metrics'],
        'alpha': out['alpha_monitor_01'],
        'gates': {k: v['gate'] for k, v in gate_brief.items()},
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
