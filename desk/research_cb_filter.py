# -*- coding: utf-8 -*-
import glob, os
import pandas as pd
import numpy as np

BASE = r'C:\Users\user\掘金'
DATA = os.path.join(BASE, 'data_cb2')
files = glob.glob(os.path.join(DATA, '*.csv'))
rows = []
for fp in files:
    try:
        d = pd.read_csv(fp, usecols=['symbol','open','high','low','close','volume','amount','pre_close','eob'])
        if len(d) < 100:
            continue
        d['date'] = pd.to_datetime(d['eob']).dt.date
        d = d.sort_values('date').reset_index(drop=True)
        d['gap'] = d['open'] / d['pre_close'] - 1.0
        d['oc_next'] = (d['close'] / d['open'] - 1.0).shift(-1)
        d['close_pos'] = (d['close'] - d['low']) / (d['high'] - d['low']).replace(0, np.nan)
        d['lower_shadow'] = (d[['open','close']].min(axis=1) - d['low']) / d['pre_close']
        d['range_prev'] = d['high'] / d['low'] - 1.0
        d['vol_ratio_prev'] = d['volume'] / d['volume'].rolling(20).mean()
        d['amt20'] = d['amount'].rolling(20).mean()
        d['ret5'] = d['close'] / d['close'].shift(5) - 1.0
        rows.append(d)
    except Exception:
        continue
p = pd.concat(rows, ignore_index=True)
p = p[(p['close'].between(80,180)) & (p['amt20']>=2e7) & p['date'].astype(str).between('2024-01-01','2026-12-08')]
p = p.dropna(subset=['oc_next','gap','close_pos','lower_shadow','range_prev','vol_ratio_prev','ret5'])
p = p[p['oc_next'].abs()<0.5]
p['year']=p['date'].astype(str).str[:4]
print('rows',len(p))

p['gap_rank'] = p.groupby('date')['gap'].rank(pct=True)
low = p[p['gap_rank']<=0.2].copy()
for col in ['close_pos','lower_shadow','vol_ratio_prev','range_prev','ret5']:
    low[col+'_rank'] = low.groupby('date')[col].rank(pct=True)

def bucket(df, mask, label):
    g=df[mask]
    if len(g)==0: return
    print('{:28s} n={:6d} mean={:+.5f} net={:+.5f} win={:.2%} med={:+.5f}'.format(
        label,len(g),g['oc_next'].mean(),g['oc_next'].mean()-0.0008,(g['oc_next']>0).mean(),g['oc_next'].median()))

print('\nLOW GAP baseline')
bucket(low, pd.Series(True,index=low.index), 'all low gap')
for col in ['close_pos','lower_shadow','vol_ratio_prev','range_prev','ret5']:
    print('\n',col)
    for q in [0.2,0.4,0.6,0.8]:
        bucket(low, low[col+'_rank']<=q, 'rank<=%.1f'%q)
    for q in [0.2,0.4]:
        bucket(low, low[col+'_rank']>=1-q, 'rank>=%.1f'%(1-q))

# triple filter: weak prior close, small lower shadow, low volume
mask = (low['close_pos']<=0.45) & (low['lower_shadow']<=low['lower_shadow'].median()) & (low['vol_ratio_prev']<=1.0)
print('\nTRIPLE weak filter')
bucket(low, mask, 'triple')
for y in ['2024','2025','2026']:
    bucket(low[low.year==y], mask.reindex(low[low.year==y].index).fillna(False), 'triple '+y)

# score variants
low['score_base'] = -low['gap']
low['score_close'] = -low['gap'] - 0.10*low['close_pos']
low['score_triple'] = -low['gap'] - 0.10*low['close_pos'] - 0.05*(low['lower_shadow']/0.02).clip(0,2) - 0.05*(low['vol_ratio_prev']).clip(0,2)
for s in ['score_base','score_close','score_triple']:
    low['_r'] = low.groupby('date')[s].rank(pct=True)
    print('\n',s)
    for q in [0.2,0.4,0.6]:
        bucket(low, low['_r']<=q, 'score rank<=%.1f'%q)
