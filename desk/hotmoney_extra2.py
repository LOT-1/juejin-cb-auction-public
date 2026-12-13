# -*- coding: utf-8 -*-
"""补充统计：2026 月度接力、连板run分布、妖股榜。"""
import json, os
import numpy as np
import pandas as pd

BASE = r'C:\Users\user\掘金\data_all'
OUT = r'C:\Users\user\掘金\desk\hotmoney_extra2.json'

C = pd.read_parquet(os.path.join(BASE, 'mx_close.parquet')).sort_index()
A = pd.read_parquet(os.path.join(BASE, 'mx_amount.parquet')).reindex(C.index)
U = pd.read_csv(os.path.join(BASE, 'universe.csv'), encoding='utf-8-sig')
NAME = dict(zip(U['symbol'], U['name']))

R = C.pct_change()
star = np.array([s.split('.')[1][:3] in ('300', '688', '689') for s in C.columns])
st = np.array(['ST' in str(NAME.get(s, '')) for s in C.columns])
thr = np.where(star, 0.196, np.where(st, 0.048, 0.098))
thr = pd.DataFrame(np.tile(thr, (len(C), 1)), index=C.index, columns=C.columns)
pre = C.index < pd.Timestamp('2020-08-24')
thr.loc[pre, [s for s in C.columns if s.split('.')[1][:3] == '300']] = 0.098
LU = (R >= thr) & C.notna() & (C.notna().cumsum() > 60)
S = pd.DataFrame(0, index=C.index, columns=C.columns, dtype=np.int16)
prev = np.zeros(C.shape[1], dtype=np.int16)
for i in range(len(C.index)):
    cur = LU.iloc[i].values
    prev = np.where(cur, prev + 1, 0)
    S.iloc[i] = prev
F1 = C.shift(-1) / C - 1
F3 = C.shift(-3) / C - 1

# 1) 2026 monthly by streak group
stk = pd.DataFrame({'s': S.stack(), 'f1': F1.stack(), 'f3': F3.stack(),
                    'date': np.repeat(C.index, C.shape[1])})
stk = stk[stk['s'] > 0].dropna(subset=['f1'])
stk['ym'] = pd.to_datetime(stk['date']).dt.strftime('%Y-%m')
stk['g'] = np.where(stk['s'] >= 3, '3板+', stk['s'].astype(str) + '板')
m = stk[stk['date'].dt.year == 2026].groupby(['ym', 'g']).agg(n=('f1', 'size'), f1=('f1', 'mean')).reset_index()
mm = []
for ym, d in m.groupby('ym'):
    row = {'ym': ym}
    for _, r in d.iterrows():
        row[r['g'] + '_n'] = int(r['n'])
        row[r['g'] + '_f1'] = round(float(r['f1']) * 100, 2)
    mm.append(row)

# 2) 连板 run 分布：一段连续涨停的峰值
runs = {}
for j, s in enumerate(C.columns):
    vals = S[s].values
    i = 0
    while i < len(vals):
        if vals[i] > 0:
            start = i
            peak = vals[i]
            while i + 1 < len(vals) and vals[i + 1] >= vals[i] + 1:
                i += 1
                peak = vals[i]
            runs.setdefault(int(peak), []).append(int(C.index[i].year))
        i += 1
run_dist = {}
for y in (2024, 2025, 2026):
    run_dist[str(y)] = {str(k): sum(1 for x in v if x == y) for k, v in runs.items()}
run_total = {str(k): len(v) for k, v in runs.items()}

# 3) 2026 妖股榜：max streak, 涨停次数, 年内涨幅
d26 = C[C.index.year == 2026]
lu26 = LU[LU.index.year == 2026]
maxs = S[S.index.year == 2026].max()
cnt = lu26.sum()
ret = (d26.iloc[-1] / d26.iloc[0] - 1) * 100
top = pd.DataFrame({'max': maxs, 'n': cnt, 'ret': ret}).dropna(subset=['max'])
top = top[top['max'] >= 2].sort_values(['max', 'n'], ascending=False).head(20)
top_rows = [dict(code=i, name=str(NAME.get(i, '')), max=int(r['max']), n=int(r['n']), ret=round(float(r['ret']), 1))
            for i, r in top.iterrows()]

json.dump(dict(month_streak=mm, run_dist=run_dist, run_total=run_total, top26=top_rows),
          open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(json.dumps(dict(month_streak=mm, run_dist=run_dist, run_total=run_total, top26=top_rows),
                 ensure_ascii=False, indent=1))
