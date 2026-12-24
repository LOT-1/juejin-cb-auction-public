# coding=utf-8
"""01 研究回测的证据报告：输入、代码、参数指纹与前视抽检。

报告只记录摘要、哈希和派生指标，不写入原始行情、绝对路径或账户信息。
样本截止日默认取 strategy_v51.RESEARCH_END，保证缓存向前滚动后旧读数仍可复核。
抽检分为两类：截断样本重算、截点之后价格扰动重算；两类都只比较截点之前的
账户收益与周频信号。
"""
from __future__ import print_function

import argparse
import hashlib
import io
import json
import os
import platform
import sys
from datetime import datetime

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import strategy_v51 as S
from backtest_v2 import COST
from backtest_v10 import run2
from backtest_v26 import blend_multi
from backtest_v37 import stats

SCHEMA = 'juejin-backtest-evidence-v1'
DATA_DIR = os.path.join(HERE, 'data')
DEFAULT_OUT = os.path.join(HERE, 'research_v52_evidence.json')
BASELINE_KEY = '01-cw0.20'
BASELINE_TOL = 1e-6


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True,
                     separators=(',', ':')).encode('utf-8')
    return sha256_bytes(raw)


def load_close_panel(symbols, cutoff=None, data_dir=DATA_DIR):
    cols = {}
    for sym in symbols:
        path = os.path.join(data_dir, sym.replace('.', '_') + '.csv')
        df = pd.read_csv(path, parse_dates=['eob']).set_index('eob').sort_index()
        cols[sym] = df['close']
    panel = pd.concat(cols, axis=1).sort_index()
    if cutoff:
        panel = panel.loc[:cutoff]
    return panel


def load_open_panel(symbols, index, data_dir=DATA_DIR):
    cols = {}
    for sym in symbols:
        path = os.path.join(data_dir, sym.replace('.', '_') + '.csv')
        df = pd.read_csv(path, parse_dates=['eob']).set_index('eob').sort_index()
        cols[sym] = df['open']
    return pd.concat(cols, axis=1).sort_index().reindex(index)


def input_fingerprint(symbols, cutoff, data_dir=DATA_DIR):
    files = {}
    cols = {}
    for sym in symbols:
        path = os.path.join(data_dir, sym.replace('.', '_') + '.csv')
        df = pd.read_csv(path, parse_dates=['eob']).set_index('eob').sort_index()
        df = df.loc[:cutoff]
        cols[sym] = df['close']
        buf = io.StringIO()
        df.round(6).to_csv(buf, index_label='eob', date_format='%Y-%m-%d')
        files[sym] = {
            'sha256': sha256_bytes(buf.getvalue().encode('utf-8')),
            'rows_used': int(len(df)),
            'start': df.index[0].strftime('%Y-%m-%d'),
            'end': df.index[-1].strftime('%Y-%m-%d'),
        }
    panel = pd.concat(cols, axis=1).sort_index()
    buf = io.StringIO()
    panel.round(8).to_csv(buf, index_label='date', date_format='%Y-%m-%d')
    return {
        'cutoff': cutoff,
        'columns': list(panel.columns),
        'rows': int(len(panel)),
        'start': panel.index[0].strftime('%Y-%m-%d'),
        'end': panel.index[-1].strftime('%Y-%m-%d'),
        'close_matrix_sha256': sha256_bytes(buf.getvalue().encode('utf-8')),
        'files': files,
    }


def code_fingerprint(files):
    out = {}
    for name in files:
        path = os.path.join(HERE, name)
        out[name] = sha256_file(path)
    return out


def strategy_spec():
    p = S.sat_params('01进攻')
    return {
        'profile': '01进攻',
        'core_weight': 0.20,
        'satellite_weight': 0.80,
        'core_parts': {'dividend_low_vol': 0.60, 'ten_year_bond': 0.25, 'gold': 0.15},
        'risk_gate_ma': 0,
        'gold_gate_ma': S.GOLD_GATE_MA,
        'universe': list(S.UNIVERSE),
        'benchmark': S.BENCH,
        'cost_one_way': float(COST),
        'satellite': {
            'graded_band': p['graded_band'],
            'stop_ma': p['stop_ma'],
            'max_corr': p['max_corr'],
            'target_vol': p['target_vol'],
            'heat_look': p['heat_look'],
            'heat_thr': p['heat_thr'],
            'heat_cut': p['heat_cut'],
            'entry_up': p['entry_up'],
            'deadband': p['deadband'],
            'cap': p['cap'],
        },
    }


def run_01_panel(panel):
    core = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0,
                      gold_ma=S.GOLD_GATE_MA)
    sat = run2(panel, list(S.UNIVERSE), **S.sat_params('01进攻'))
    acct = blend_multi([core, sat['_ret']], [0.20, 0.80], COST)
    return acct.dropna(), sat['_sig']


def period_stats(acct):
    full = stats(acct)
    oos = stats(acct.loc['2023-01-01':])
    return {'full': full, 'since_2023': oos}


def compare_series(a, b, cutoff=None):
    x, y = a.copy(), b.copy()
    if cutoff:
        x = x.loc[:cutoff]
        y = y.loc[:cutoff]
    idx = x.index.intersection(y.index)
    if not len(idx):
        return {'n_common': 0, 'n_a': int(len(x)), 'n_b': int(len(y)),
                'max_abs_diff': None, 'pass': False}
    diff = (x.loc[idx] - y.loc[idx]).abs()
    return {
        'n_common': int(len(idx)),
        'n_a': int(len(x)),
        'n_b': int(len(y)),
        'max_abs_diff': float(diff.max()),
        'mean_abs_diff': float(diff.mean()),
    }


def signal_digest(signals, cutoff=None):
    rows = []
    for dt in sorted(signals):
        if cutoff and dt > pd.Timestamp(cutoff):
            continue
        w = signals[dt]
        rows.append([pd.Timestamp(dt).strftime('%Y-%m-%d'),
                     [[k, round(float(v), 10)] for k, v in sorted(w.items())]])
    return sha256_json(rows)


def pick_friday_cutoffs(index, end, n=3):
    end = pd.Timestamp(end)
    fridays = [d for d in index if d.weekday() == 4 and d <= end]
    if len(fridays) < 12:
        return []
    out = []
    for frac in (0.30, 0.60, 0.85):
        k = int(round((len(fridays) - 1) * frac))
        dt = fridays[k]
        if dt not in out:
            out.append(dt)
    return [d.strftime('%Y-%m-%d') for d in out[:n]]


def _probe_one(panel, run_fn, cutoff, perturb=False):
    base_acct, base_sig = run_fn(panel)
    if perturb:
        cut = pd.Timestamp(cutoff)
        post = panel.index > cut
        alt = panel.copy()
        rng = np.random.RandomState(20261224)
        shock = np.exp(rng.normal(0.0, 0.5, size=(int(post.sum()), panel.shape[1])))
        alt.loc[post, :] = alt.loc[post, :].values * shock
        label = 'perturb'
    else:
        alt = panel.loc[:cutoff].copy()
        label = 'truncate'
    alt_acct, alt_sig = run_fn(alt)
    cmp = compare_series(base_acct, alt_acct, cutoff=cutoff)
    digest_base = signal_digest(base_sig, cutoff=cutoff)
    digest_alt = signal_digest(alt_sig, cutoff=cutoff)
    cmp.update({
        'kind': label,
        'cutoff': cutoff,
        'signal_digest_base': digest_base,
        'signal_digest_alt': digest_alt,
        'signal_digest_match': digest_base == digest_alt,
        'same_series_length': cmp['n_a'] == cmp['n_b'],
        'pass': (cmp['max_abs_diff'] is not None
                 and cmp['max_abs_diff'] <= 1e-12
                 and cmp['n_a'] == cmp['n_b']
                 and digest_base == digest_alt),
    })
    return cmp


def run_probes(panel, run_fn, cutoff, perturb_factor=None):
    cutoffs = pick_friday_cutoffs(panel.index, cutoff)
    truncation = [_probe_one(panel, run_fn, c, perturb=False) for c in cutoffs]
    perturbation = [_probe_one(panel, run_fn, c, perturb=True) for c in cutoffs]
    return {'truncation': truncation, 'perturbation': perturbation}


def build_evidence(panel=None, data_dir=DATA_DIR, cutoff=None, out_path=DEFAULT_OUT):
    cutoff = cutoff or S.RESEARCH_END
    need = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]
    if panel is None:
        panel = load_close_panel(need, cutoff=cutoff, data_dir=data_dir)
    else:
        panel = panel.loc[:cutoff].copy()

    acct, _ = run_01_panel(panel)
    recomputed = stats(acct)
    with io.open(os.path.join(HERE, 'research_v52.json'), encoding='utf-8') as fh:
        reported = json.load(fh)[BASELINE_KEY]['full']
    diffs = {k: abs(float(recomputed[k]) - float(reported[k]))
             for k in ('cagr', 'mdd', 'sharpe')}
    diffs['n'] = abs(int(recomputed['n']) - int(reported['n']))
    within = all(diffs[k] <= BASELINE_TOL for k in ('cagr', 'mdd', 'sharpe'))
    within = within and diffs['n'] == 0

    probe = run_probes(panel, run_01_panel, cutoff)
    code_files = ['strategy_v51.py', 'backtest_v10.py', 'backtest_v26.py',
                  'backtest_v37.py', 'backtest_v3.py', 'backtest_v2.py',
                  'research_v52.py']
    report = {
        'schema': SCHEMA,
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'evidence_grade': 'B',
        'scope': 'research baseline only; no production change',
        'sample': {
            'cutoff': cutoff,
            'start': acct.index[0].strftime('%Y-%m-%d'),
            'end': acct.index[-1].strftime('%Y-%m-%d'),
            'n_days': int(len(acct)),
        },
        'inputs': input_fingerprint(need, cutoff, data_dir=data_dir),
        'code': code_fingerprint(code_files),
        'environment': {
            'python': platform.python_version(),
            'numpy': np.__version__,
            'pandas': pd.__version__,
        },
        'strategy': strategy_spec(),
        'baseline': {
            'key': BASELINE_KEY,
            'tolerance': BASELINE_TOL,
            'reported': reported,
            'recomputed': period_stats(acct),
            'abs_diff': diffs,
            'within_tolerance': bool(within),
        },
        'probes': probe,
        'limitations': [
            '前视检查是抽检，不构成对数据源历史时点与复权口径的完备证明。',
            '收益为日线收盘到收盘研究口径，未模拟次日开盘成交、冲击成本与盘口排队。',
            '输入指纹覆盖本地复权缓存，不覆盖上游数据商的重述与停牌处理差异。',
        ],
    }
    if out_path:
        with io.open(out_path, 'w', encoding='utf-8', newline='') as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1, default=str)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=DEFAULT_OUT)
    ap.add_argument('--cutoff', default=S.RESEARCH_END)
    args = ap.parse_args()
    rep = build_evidence(cutoff=args.cutoff, out_path=args.out)
    base = rep['baseline']
    print('sample %s ~ %s n=%d' % (rep['sample']['start'], rep['sample']['end'],
                                   rep['sample']['n_days']))
    print('baseline reproduced=%s abs_diff=%s' % (
        base['within_tolerance'], base['abs_diff']))
    for kind in ('truncation', 'perturbation'):
        rows = rep['probes'][kind]
        ok = sum(1 for r in rows if r['pass'])
        print('%s probe %d/%d pass' % (kind, ok, len(rows)))
    print('OUT', args.out)


if __name__ == '__main__':
    main()