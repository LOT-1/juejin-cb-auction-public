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
        if len(d) < 100: continue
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
    except Exception: continue
p = pd.concat(rows, ignore_index=True)
p = p[(p['close'].between(80,180)) & (p['amt20']>=2e7) & p['date'].astype(str).between('2024-01-01','2026-12-08')]
p = p.dropna(subset=['oc_next','gap','close_pos','lower_shadow','range_prev','vol_ratio_prev','ret5'])
p = p[p['oc_next'].abs()<0.5]
p['year']=p['date'].astype(str).str[:4]
p['gap_rank'] = p.groupby('date')['gap'].rank(pct=True)
low = p[p['gap_rank']<=0.2].copy()
print('low rows',len(low))

def topn(df, score, n=3):
    out=[]
    for d,g in df.groupby('date'):
        if len(g)<n: continue
        out.append(g.nlargest(n, score)['oc_next'])
    if not out: return None
    s=pd.concat(out)
    return len(s), s.mean(), (s>0).mean(), s.mean()-0.0008

scores = {
 'current': lambda x: -x['gap'] + 0.10*x['vol_ratio_prev'].clip(-2,2) + 0.05*x['range_prev'].clip(0,0.2),
 'rev_vol_rng': lambda x: -x['gap'] - 0.10*x['vol_ratio_prev'].clip(-2,2) - 0.05*x['range_prev'].clip(0,0.2),
 'rev_all': lambda x: -x['gap'] - 0.10*x['vol_ratio_prev'].clip(-2,2) - 0.05*x['range_prev'].clip(0,0.2)
            - 0.10*x['close_pos'].clip(0,1) - 0.05*(x['lower_shadow']/0.02).clip(0,2),
 'gap_only': lambda x: -x['gap'],
 'quality': lambda x: -x['gap'] - 0.10*x['range_prev'].clip(0,0.2) - 0.05*(x['lower_shadow']/0.02).clip(0,2),
}
for name, fn in scores.items():
    low['_score']=fn(low)
    r=topn(low, '_score', 3)
    print('{:12s} n={} mean={:+.5f} win={:.2%} net={:+.5f}'.format(name, r[0], r[1], r[2], r[3]))

# top 1,2,5 for best
for name in ['current','rev_vol_rng','rev_all','quality']:
    low['_score']=scores[name](low)
    for n in [1,2,3,5]:
        r=topn(low, '_score', n)
        print('{:12s} top{} mean={:+.5f} net={:+.5f} win={:.2%}'.format(name,n,r[1],r[3],r[2]))

# year split for current vs rev
for name in ['current','rev_vol_rng','rev_all']:
    low['_score']=scores[name](low)
    print('\n',name)
    for y in ['2024','2025','2026']:
        r=topn(low[low.year==y], '_score', 3)
        print(y, 'n',r[0],'mean',round(r[1],5),'net',round(r[3],5),'win',round(r[2],4))
