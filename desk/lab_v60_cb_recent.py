# coding=utf-8
"""v60b: 用 data_cb2 日线（含 12-09~12-22 最近两周）检验低开反转策略的近期状态。"""
from __future__ import print_function, unicode_literals

import glob
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load_panel():
    fs = glob.glob(os.path.join(ROOT, 'data_cb2', '*.csv'))
    rows = []
    for f in fs:
        try:
            d = pd.read_csv(f, encoding='utf-8')
        except Exception:
            continue
        if 'bob' not in d.columns or not len(d):
            continue
        d['bob'] = pd.to_datetime(d['bob'])
        d = d[d['bob'] >= '2026-01-01']
        if len(d):
            rows.append(d[['symbol', 'open', 'high', 'low', 'close', 'amount', 'pre_close', 'bob']])
    p = pd.concat(rows, ignore_index=True).sort_values(['symbol', 'bob']).reset_index(drop=True)
    g = p.groupby('symbol')
    p['ret1'] = g['close'].pct_change().shift(1)
    p['mom5'] = g['close'].pct_change(5).shift(1)
    p['amt20'] = g['amount'].transform(lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    p['hi1'] = g['high'].shift(1)
    p['lo1'] = g['low'].shift(1)
    p['range1'] = p['hi1'] / p['lo1'] - 1.0
    p['gap'] = (p['open'] / p['pre_close'] - 1.0) * 100.0
    p['r_oc'] = (p['close'] / p['open'] - 1.0) * 100.0 - 0.10
    p = p.dropna(subset=['pre_close', 'ret1', 'mom5', 'amt20', 'hi1', 'lo1', 'open'])
    return p.sort_values(['bob', 'symbol']).reset_index(drop=True)


def zs(s):
    sd = s.std()
    return (s - s.mean()) / sd if sd and sd > 1e-12 else s * 0.0


def run_day(day, n=5):
    c = day[(day['amt20'] >= 2e7) & (day['pre_close'] >= 90) & (day['pre_close'] <= 250) &
            (day['ret1'] >= -0.05) & (day['range1'] <= 0.20)]
    c = c[(c['gap'] >= -6.0) & (c['gap'] <= -0.2)]
    if not len(c):
        return 0.0, 0, {}
    sc = 0.4 * zs(-c['gap']) + 0.4 * zs(c['mom5']) + 0.2 * zs(c['amt20'])
    sub = c.assign(score=sc).sort_values('score', ascending=False).head(n)
    w = min(0.90 / len(sub), 0.45)
    feats = {'med_gap': float(day['gap'].median()),
             'breadth': float((day['gap'] > 0).mean()),
             'n_all': len(day)}
    return float((sub['r_oc'].values * w).sum()), len(sub), feats


def summarize(label, vals, feats):
    v = np.array(vals, float)
    if not len(v):
        print('%-28s n=0' % label)
        return
    mu = v.mean(); sd = v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0); dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    print('%-28s n=%2d 日均 %+7.3f%%  累计 %+7.2f%%  t %+5.2f  胜率 %4.0f%%  回撤 %6.2f%%' % (
        label, len(v), mu, (cum[-1] - 1) * 100, mu / (sd / np.sqrt(len(v))) if sd else 0,
        (v > 0).mean() * 100, dd))


def main():
    p = load_panel()
    dates = sorted(p['bob'].unique())
    print('面板：%s ~ %s，%d 日，%d 券' % (dates[0], dates[-1], len(dates), p['symbol'].nunique()))
    # 等权转债市场指数（日收益）
    mkt = p.groupby('bob').apply(lambda x: float((x['close'] / x['pre_close'] - 1.0).median()))
    mkt = mkt.sort_index()
    mom5_prev = (mkt.rolling(5).sum()).shift(1) * 100
    ma10_prev = mkt.rolling(10).mean().shift(1)
    below_prev = (mkt.shift(1) < ma10_prev)
    res = {'all': [], 'recent': []}
    rows = []
    for d in dates:
        day = p[p['bob'] == d]
        r, nt, f = run_day(day)
        rows.append({'date': pd.Timestamp(d).strftime('%Y-%m-%d'), 'ts': d, 'r': r, 'nt': nt,
                     'med_gap': f.get('med_gap', np.nan),
                     'breadth': f.get('breadth', np.nan)})
    df = pd.DataFrame(rows)
    mom_map = {pd.Timestamp(k).strftime('%Y-%m-%d'): v for k, v in mom5_prev.items() if pd.notna(v)}
    df['mom5_prev'] = df['date'].astype(str).map(mom_map).astype(float)
    print('\n最近 15 日逐日：')
    for _, x in df.tail(15).iterrows():
        print('  %s  r=%+6.2f%%  n=%d  med_gap=%+5.2f  breadth=%.2f' % (
            x['date'], x['r'], x['nt'], x['med_gap'] if pd.notna(x['med_gap']) else 0,
            x['breadth'] if pd.notna(x['breadth']) else 0))
    print('\n全样本 vs 近 15 日：')
    summarize('全样本 基准', df['r'].values, df)
    summarize('近15日 基准', df.tail(15)['r'].values, df)
    # 门槛只用昨日指数动量（mom5_prev 已在上面按日期字符串映射）
    for nm, fn in [
        ('mom5_prev>=-2%', lambda x: x['mom5_prev'] >= -2.0),
        ('mom5_prev>=-1%', lambda x: x['mom5_prev'] >= -1.0),
        ('med_gap>=-0.4', lambda x: x['med_gap'] >= -0.4),
        ('breadth>=0.20', lambda x: x['breadth'] >= 0.20),
        ('gap>=-0.4&mom>=-1', lambda x: x['med_gap'] >= -0.4 and x['mom5_prev'] >= -1.0),
    ]:
        sub = df[df.apply(fn, axis=1)]
        summarize(nm + ' 全', sub['r'].values, df)
        summarize(nm + ' 近15', sub.tail(15)['r'].values, df)
    out = os.path.join(ROOT, 'research', 'v60b_cb_recent.json')
    df.to_json(out, orient='records', force_ascii=False, indent=1)
    print('\nOUT', out)


if __name__ == '__main__':
    main()