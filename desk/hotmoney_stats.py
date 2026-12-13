# -*- coding: utf-8 -*-
"""游资生态的本地数据底稿：涨停/连板/接力溢价/市场热度。"""
import json
import os

import numpy as np
import pandas as pd

BASE = r'C:\Users\user\掘金\data_all'
OUT = r'C:\Users\user\掘金\desk\hotmoney_stats.json'

C = pd.read_parquet(os.path.join(BASE, 'mx_close.parquet')).sort_index()
A = pd.read_parquet(os.path.join(BASE, 'mx_amount.parquet')).reindex(C.index)
U = pd.read_csv(os.path.join(BASE, 'universe.csv'), encoding='utf-8-sig')
NAME = dict(zip(U['symbol'], U['name']))
R = C.pct_change()

# 板块与涨停阈值
main = np.array([s.split('.')[1][:3] not in ('300', '688', '689', '430', '830', '831', '832', '833', '834', '835', '836', '837', '838', '839', '870', '871', '872', '873') for s in C.columns])
star = np.array([s.split('.')[1][:3] in ('300', '688', '689') for s in C.columns])
st = np.array(['ST' in str(NAME.get(s, '')) for s in C.columns])

thr = np.where(star, 0.196, np.where(st, 0.048, 0.098))
thr = pd.DataFrame(np.tile(thr, (len(C), 1)), index=C.index, columns=C.columns)
# 创业板 2020-08-24 起 20cm
pre = C.index < pd.Timestamp('2020-08-24')
thr.loc[pre, [s for s in C.columns if s.split('.')[1][:3] == '300']] = 0.098

LU = R >= thr
LU = LU & C.notna()
# 剔除上市不足 60 日
listed = C.notna().cumsum()
LU = LU & (listed > 60)

# 连板高度
S = pd.DataFrame(0, index=C.index, columns=C.columns, dtype=np.int16)
prev = np.zeros(C.shape[1], dtype=np.int16)
for i in range(len(C.index)):
    cur = LU.iloc[i].values
    prev = np.where(cur, prev + 1, 0)
    S.iloc[i] = prev

F1 = C.shift(-1) / C - 1
F3 = C.shift(-3) / C - 1
F5 = C.shift(-5) / C - 1

rows = []
for i, d in enumerate(C.index):
    s = S.iloc[i]
    active = s[s > 0]
    rows.append(dict(date=d, lu=int(len(active)), max_streak=int(active.max()) if len(active) else 0,
                     l2=int((active >= 2).sum()), l3=int((active >= 3).sum()),
                     l4=int((active >= 4).sum()), l5=int((active >= 5).sum()),
                     amt=float(A.iloc[i].sum()) / 1e8))
D = pd.DataFrame(rows).set_index('date')

out = {}


def year_stats(y):
    d = D[D.index.year == y]
    if len(d) == 0:
        return None
    return dict(year=int(y), days=int(len(d)), lu=round(float(d['lu'].mean()), 1),
                amt=round(float(d['amt'].mean()), 0), max_streak=int(d['max_streak'].max()),
                avg_max=round(float(d['max_streak'].mean()), 1),
                lian=round(float((d['l2'].sum() / max(d['lu'].sum(), 1)) * 100), 1))


out['year'] = [x for x in (year_stats(y) for y in range(2019, 2027)) if x]

# 2026 月度
m = D[D.index.year == 2026].resample('M').agg({'lu': 'mean', 'max_streak': 'max', 'amt': 'mean'})
out['month26'] = [dict(month=str(i.date())[:7], lu=round(float(v.lu), 1), max_streak=int(v.max_streak),
                       amt=round(float(v.amt), 0)) for i, v in m.iterrows()]

# 接力溢价：按连板高度分组的前瞻收益
stk = pd.DataFrame({'s': S.stack(), 'f1': F1.stack(), 'f3': F3.stack(), 'f5': F5.stack(),
                    'y': pd.Series(C.index.year, index=C.index).repeat(C.shape[1]).values})
stk = stk[stk['s'] > 0].dropna(subset=['f1'])
stk['g'] = np.where(stk['s'] >= 5, '5板+', stk['s'].astype(str) + '板')
g = stk.groupby('g').agg(n=('f1', 'size'), f1=('f1', 'mean'), f1m=('f1', 'median'),
                         f3=('f3', 'mean'), f5=('f5', 'mean'), win=('f1', lambda x: (x > 0).mean()))
order = ['1板', '2板', '3板', '4板', '5板+']
out['streak'] = [dict(g=k, n=int(g.loc[k, 'n']), f1=round(g.loc[k, 'f1'] * 100, 2),
                      f1m=round(g.loc[k, 'f1m'] * 100, 2), f3=round(g.loc[k, 'f3'] * 100, 2),
                      f5=round(g.loc[k, 'f5'] * 100, 2), win=round(g.loc[k, 'win'] * 100, 1))
                 for k in order if k in g.index]

s26 = stk[stk['y'] == 2026]
g26 = s26.groupby('g').agg(n=('f1', 'size'), f1=('f1', 'mean'), f3=('f3', 'mean'))
out['streak26'] = [dict(g=k, n=int(g26.loc[k, 'n']), f1=round(g26.loc[k, 'f1'] * 100, 2),
                        f3=round(g26.loc[k, 'f3'] * 100, 2)) for k in order if k in g26.index]

# 20cm vs 10cm
stk2 = pd.DataFrame({'s': S.stack(), 'f1': F1.stack(), 'star': np.tile(star, len(C))})
stk2 = stk2[stk2['s'] > 0].dropna(subset=['f1'])
for lab, mask in (('10cm', ~stk2['star']), ('20cm', stk2['star'])):
    x = stk2[mask]['f1']
    out['board_' + lab] = dict(n=int(len(x)), f1=round(float(x.mean()) * 100, 2), win=round(float((x > 0).mean()) * 100, 1))

# 2026 最近 60 日热度
last = D.tail(60)
out['now'] = dict(date=str(D.index[-1].date()), lu60=round(float(last['lu'].mean()), 1),
                  max60=int(last['max_streak'].max()), amt60=round(float(last['amt'].mean()), 0),
                  lu_last=int(D['lu'].iloc[-1]), max_last=int(D['max_streak'].iloc[-1]))

# 全市场成交额趋势（亿元）
out['amt_yearly'] = [dict(year=y, amt=round(float(D[D.index.year == y]['amt'].mean()), 0)) for y in range(2019, 2027) if (D.index.year == y).any()]

json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
