# -*- coding: utf-8 -*-
import glob, os, json
import pandas as pd
import numpy as np

BASE = r'C:\Users\user\掘金'
DATA = os.path.join(BASE, 'data_cb2')
OUT = os.path.join(BASE, 'desk')

files = glob.glob(os.path.join(DATA, '*.csv'))
rows = []
for fp in files:
    try:
        d = pd.read_csv(fp, usecols=['symbol','open','high','low','close','volume','amount','pre_close','eob'])
        if len(d) < 100:
            continue
        d['date'] = pd.to_datetime(d['eob']).dt.date
        d = d.sort_values('date').reset_index(drop=True)
        d['oc'] = d['close'] / d['open'] - 1.0
        d['gap'] = d['open'] / d['pre_close'] - 1.0
        d['intra'] = d['close'] / d['open'] - 1.0
        rng = (d['high'] - d['low']).replace(0, np.nan)
        d['close_pos'] = (d['close'] - d['low']) / rng
        d['lower_shadow'] = (d[['open','close']].min(axis=1) - d['low']) / d['pre_close']
        d['upper_shadow'] = (d['high'] - d[['open','close']].max(axis=1)) / d['pre_close']
        d['ret5'] = d['close'] / d['close'].shift(5) - 1.0
        d['ret20'] = d['close'] / d['close'].shift(20) - 1.0
        d['volr'] = d['volume'] / d['volume'].rolling(20).mean()
        d['amt20'] = d['amount'].rolling(20).mean()
        d['price'] = d['close']
        d['oc_next'] = d['oc'].shift(-1)
        d['gap_next'] = d['gap'].shift(-1)
        rows.append(d)
    except Exception:
        continue

p = pd.concat(rows, ignore_index=True)
p = p[(p['price'].between(80, 180)) & (p['amt20'] >= 2e7)]
p = p[p['date'].astype(str).between('2024-01-01', '2026-12-08')]
p = p.dropna(subset=['oc_next', 'gap', 'close_pos', 'lower_shadow', 'upper_shadow', 'ret5', 'ret20', 'volr'])
p = p[p['oc_next'].abs() < 0.5]
print('rows', len(p), 'symbols', p['symbol'].nunique(), 'days', p['date'].nunique())

feats = ['gap','intra','close_pos','lower_shadow','upper_shadow','ret5','ret20','volr']

def cross_rank(df, col):
    return df.groupby('date')[col].rank(pct=True)

def ic(df, col, target='oc_next'):
    out = []
    for d, g in df.groupby('date'):
        if len(g) < 20:
            continue
        out.append(g[col].corr(g[target], method='spearman'))
    return np.nanmean(out), np.nanstd(out), len(out)

res = {}
for f in feats:
    icv = ic(p, f)
    res[f] = {'ic': round(float(icv[0]), 4), 'ic_std': round(float(icv[1]), 4), 'days': icv[2]}

# cross-sectional quintiles
qrows = []
for f in feats:
    p['_rank'] = cross_rank(p, f)
    p['_q'] = pd.qcut(p['_rank'], 5, labels=False, duplicates='drop')
    for q, g in p.groupby('_q'):
        qrows.append({'feat': f, 'q': int(q), 'n': len(g), 'mean': float(g['oc_next'].mean()),
                      'win': float((g['oc_next'] > 0).mean()), 'median': float(g['oc_next'].median())})
q = pd.DataFrame(qrows)
# print top/bottom
for f in feats:
    x = q[q.feat == f]
    print('\n', f, res[f])
    print(x[['q','n','mean','win','median']].to_string(index=False))

# raw low gap buckets
p['_gapq'] = pd.qcut(p['gap'], 5, labels=False, duplicates='drop')
print('\nGAP buckets')
print(p.groupby('_gapq').agg(n=('oc_next','size'), mean=('oc_next','mean'), win=('oc_next', lambda x:(x>0).mean()), median=('oc_next','median')).to_string())

# conditional: gap low + close_pos / lower shadow
for f in ['close_pos','lower_shadow','volr']:
    p['_fr'] = p.groupby('date')[f].rank(pct=True)
    lowgap = p[p['gap'] <= p.groupby('date')['gap'].transform(lambda x: x.quantile(0.2))]
    lowgap = lowgap.copy()
    lowgap['_q'] = pd.qcut(lowgap['_fr'], 3, labels=False, duplicates='drop')
    g = lowgap.groupby('_q').agg(n=('oc_next','size'), mean=('oc_next','mean'), win=('oc_next', lambda x:(x>0).mean()), median=('oc_next','median'))
    print('\nLOW GAP +', f)
    print(g.to_string())

print('\nIC', json.dumps(res, ensure_ascii=False))
