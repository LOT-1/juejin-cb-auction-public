# coding=utf-8
"""v22 因子实验室：统一口径扫描日线候选因子与出场时点。

纪律：
  1) 所有特征只用截至昨日（data_date = 上一交易日）的数据，与生产 09:22 对齐；
  2) 候选池、评分权重、n=5、10:30 出场全部沿用 bt_clean（10bp 成本）；
  3) 因子先看原始 RankIC，再看对基线复合分的增量残差 IC，不能只看单因子 IC；
  4) 任何新因子如果不提高组合日均/复利或改善回撤，一律不进生产。

用法：
  python desk/factor_lab_v22.py             # 打印表
  python desk/factor_lab_v22.py --write     # 同时写 research/v22/factor_lab_v22.json

结果（2026-12-19 夜）已全部否决，只留作后续研究对照与防止重复踩坑。
"""
from __future__ import print_function

import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)

import bt_rrst_style as bs  # noqa: E402
import bt_clean as b        # noqa: E402


def build_features(t):
    """在 t 上补截至昨日可算的日线特征（不含任何当日信息）。"""
    t = t.sort_values(['sym', 'date']).reset_index(drop=True)
    g = t.groupby('sym')
    prev_c = g['close'].shift(1)
    t['clv_prev'] = ((t['prev'] - t['prev_lo']) /
                     (t['prev_hi'] - t['prev_lo'] + 1e-12)).clip(0, 1)
    t['amt_prev_ratio'] = (g['amt'].shift(1) / t['amt20']).clip(0, 5)
    t['ehpr_prev'] = (t['prev_hi'] / t['prev'] - 1.0).clip(-0.1, 0.5)
    t['mom5x'] = prev_c / g['close'].shift(6) - 1.0
    t['mom10x'] = prev_c / g['close'].shift(11) - 1.0
    t['mom20x'] = prev_c / g['close'].shift(21) - 1.0
    t['maxret20'] = g['own_ret'].transform(
        lambda s: s.shift(1).rolling(20, min_periods=10).max())
    t['minret20'] = g['own_ret'].transform(
        lambda s: s.shift(1).rolling(20, min_periods=10).min())
    t['vol5x'] = g['own_ret'].transform(
        lambda s: s.shift(1).rolling(5, min_periods=3).std())
    t['skew20'] = g['own_ret'].transform(
        lambda s: s.shift(1).rolling(20, min_periods=10).skew())
    return t


def _rank_ic(x, y):
    xr = pd.Series(x).rank().values
    yr = pd.Series(y).rank().values
    if xr.std() <= 1e-12 or yr.std() <= 1e-12:
        return np.nan
    return float(np.corrcoef(xr, yr)[0, 1])


def _zs(a):
    a = np.asarray(a, float)
    sd = a.std(ddof=1) if len(a) > 1 else 0.0
    return (a - a.mean()) / sd if sd > 1e-12 else a * 0.0


def scan(t, col):
    raw_ic, res_ic, coef = [], [], []
    for _, g0 in t.groupby('date'):
        c = b.pool(g0)
        if len(c) < 5:
            continue
        x = c[col].values.astype(float)
        y = c['n1030'].values.astype(float)
        base = (0.4 * _zs(-c['gap'].values) + 0.4 * _zs(c['mom5'].values) +
                0.2 * _zs(c['amt20'].values))
        ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(base)
        if ok.sum() < 5:
            continue
        x, y, base = x[ok], y[ok], base[ok]
        raw_ic.append(_rank_ic(x, y))
        xm = (x - x.mean()) / (x.std(ddof=1) + 1e-12)
        bm = (base - base.mean()) / (base.std(ddof=1) + 1e-12)
        beta = float((xm * bm).sum() / ((bm * bm).sum() + 1e-12))
        res = xm - beta * bm
        res_ic.append(_rank_ic(res, y))
        X = np.column_stack([np.ones(len(x)), bm, xm])
        coef.append(np.linalg.lstsq(X, y, rcond=None)[0][2])
    raw_ic = np.array([v for v in raw_ic if np.isfinite(v)], float)
    res_ic = np.array([v for v in res_ic if np.isfinite(v)], float)
    coef = np.array(coef, float)

    def mt(a):
        return float(a.mean()), float(a.mean() / (a.std(ddof=1) / np.sqrt(len(a))))

    rm, rt = mt(raw_ic)
    sm, st = mt(res_ic)
    return {'raw_ic': rm, 'raw_t': rt, 'resid_ic': sm, 'resid_t': st,
            'fm_coef': float(coef.mean()), 'days': int(len(raw_ic))}


def main():
    t, R = bs.prepare()
    t = build_features(t)
    cols = ['clv_prev', 'amt_prev_ratio', 'ehpr_prev', 'mom5x', 'mom10x',
            'mom20x', 'vol5x', 'maxret20', 'minret20', 'skew20']
    rows = {}
    print('样本：%d 券日 / %d 只 / %d 日（%s ~ %s）' % (
        len(t), t['sym'].nunique(), t['date'].nunique(),
        t['date'].min(), t['date'].max()))
    print('%-16s %9s %7s %10s %7s %9s' % (
        'factor', 'rawIC', 't', 'residIC', 't', 'FMcoef'))
    for col in cols:
        r = scan(t, col)
        rows[col] = r
        print('%-16s %+9.4f %+7.2f %+10.4f %+7.2f %+9.2f' % (
            col, r['raw_ic'], r['raw_t'], r['resid_ic'], r['resid_t'],
            r['fm_coef']))

    exits = {}
    print('\n=== v21.5 出场时点（同一批 top5，成本 10bp）===')
    for lab, col in (('10:00', 'n1000'), ('10:30', 'n1030'), ('close', 'nclose')):
        got = bs.run_variant(t, R, col=col, gamma=0.30)
        v = np.asarray(got['v'], float)
        ic = np.array(got['ic'], float)
        st = bs.stats(v, ic)
        exits[lab] = st
        print('  %-6s 日均 %+.4f%%  t %.2f  回撤 %.2f%%  复利 %+.1f%%  RankIC %.4f' % (
            lab, st['mu'], st['t'], st['dd'], st['comp'], st['ic']))

    if '--write' in sys.argv:
        out_dir = os.path.join(ROOT, 'research', 'v22')
        if not os.path.isdir(out_dir):
            os.makedirs(out_dir)
        payload = {'generated_at': '2026-12-19', 'days': int(t['date'].nunique()),
                   'symbols': int(t['sym'].nunique()), 'factors': rows,
                   'v21_5_exits': exits}
        path = os.path.join(out_dir, 'factor_lab_v22.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        print('\nwritten', path)


if __name__ == '__main__':
    main()