# -*- coding: utf-8 -*-
"""可转债总报告的数据底稿：结构、收益、分组前瞻、宽度、季节、信用事件。"""
import glob
import json
import os

import numpy as np
import pandas as pd

ROOT = r'C:\Users\user\掘金'


def load():
    close, amount = {}, {}
    for f in sorted(glob.glob(os.path.join(ROOT, 'data_cb2', '*.csv'))):
        sym = os.path.basename(f)[:-4].replace('_', '.')
        x = pd.read_csv(f, usecols=['eob', 'close', 'amount'])
        if len(x) < 30:
            continue
        x['eob'] = pd.to_datetime(x['eob']).dt.tz_localize(None)
        x = x.drop_duplicates('eob').set_index('eob')
        close[sym], amount[sym] = x['close'], x['amount']
    P = pd.DataFrame(close).sort_index()
    A = pd.DataFrame(amount).reindex(P.index)
    return P, A


P, A = load()
R = P.pct_change()
W = ((P >= 80) & (P <= 150) & P.notna()).astype(float)
W = W.div(W.sum(axis=1), axis=0)
IDX = (1 + (W.shift(1) * R).sum(axis=1).fillna(0)).cumprod()
above = (P > P.rolling(20).mean()).sum(axis=1) / P.notna().sum(axis=1)

out = {}
years = list(range(2019, 2027))
struct = []
for y in years:
    d = P.index[P.index.year == y]
    if len(d) == 0:
        continue
    last = d[-1]
    px = P.loc[last].dropna()
    alive = len(px)
    new = sum(1 for s in P.columns if P[s].first_valid_index() is not None
              and P[s].first_valid_index().year == y)
    dead = 0
    for s in P.columns:
        lv = P[s].last_valid_index()
        if lv is not None and lv.year == y and lv < P.index[-1] - pd.Timedelta(days=20):
            dead += 1
    struct.append(dict(year=y, alive=alive, new=new, dead=dead,
                       med=float(px.median()), below100=float((px < 100).mean()),
                       below90=float((px < 90).mean()), above130=float((px > 130).mean())))
out['struct'] = struct

# 年度收益与回撤
ann = []
for y in years:
    r = R.loc[R.index.year == y]
    if len(r) == 0:
        continue
    e = (1 + (W.shift(1) * r).sum(axis=1).fillna(0)).cumprod()
    nav = (1 + (W.shift(1) * r).sum(axis=1).fillna(0)).cumprod()
    dd = (nav / nav.cummax() - 1).min()
    ann.append(dict(year=y, ret=float(e.iloc[-1] - 1), mdd=float(dd)))
out['annual'] = ann

# 月度季节性
m = []
for mo in range(1, 13):
    r = R[R.index.month == mo]
    if len(r) == 0:
        continue
    e = (1 + (W.shift(1) * r).sum(axis=1).fillna(0)).cumprod()
    # 按年分组后平均
    byy = e.groupby(e.index.year).last() - 1
    m.append(dict(month=mo, mean=float(byy.mean())))
out['month'] = m

# 价格分组前瞻
f20 = P.shift(-20) / P - 1
f60 = P.shift(-60) / P - 1
obs = pd.DataFrame({'px': P.stack(), 'f20': f20.stack(), 'f60': f60.stack()}).dropna(subset=['px'])
obs['bucket'] = pd.cut(obs['px'], [0, 90, 100, 110, 120, 130, 5000],
                       labels=['<90', '90-100', '100-110', '110-120', '120-130', '>130'])
g = obs.groupby('bucket', observed=True).agg(n=('f20', 'size'), f20=('f20', 'median'), f60=('f60', 'median'))
out['price_bucket'] = [dict(bucket=str(k), n=int(v.n), f20=float(v.f20 * 100), f60=float(v.f60 * 100))
                       for k, v in g.iterrows()]

# 动量/波动分位
mom = P / P.shift(20) - 1
vol = R.rolling(20).std()
mrank = mom.rank(axis=1, pct=True)
vrank = vol.rank(axis=1, pct=True)
o2 = pd.DataFrame({'m': mrank.stack(), 'v': vrank.stack(), 'f20': f20.stack()}).dropna()
c1 = pd.cut(o2['m'], [0, .2, .4, .6, .8, 1], labels=['最弱', '弱', '中', '强', '最强'])
c2 = pd.cut(o2['v'], [0, .2, .4, .6, .8, 1], labels=['最低', '低', '中', '高', '最高'])
out['mom'] = [dict(b=str(k), v=float(x * 100)) for k, x in o2.groupby(c1, observed=True)['f20'].median().items()]
out['vol'] = [dict(b=str(k), v=float(x * 100)) for k, x in o2.groupby(c2, observed=True)['f20'].median().items()]

# 宽度分组
fi = IDX.shift(-20) / IDX - 1
bd = pd.DataFrame({'b': above, 'f': fi}).dropna()
bd['bucket'] = pd.cut(bd['b'], [-.01, .2, .4, .6, .8, 1.01], labels=['<20%', '20-40%', '40-60%', '60-80%', '>80%'])
g2 = bd.groupby('bucket', observed=True).agg(n=('f', 'size'), f=('f', 'mean'))
out['breadth'] = [dict(b=str(k), n=int(v.n), v=float(v.f * 100)) for k, v in g2.iterrows()]

# 高价消失概率
last_dates = {s: P[s].last_valid_index() for s in P.columns}
hi = obs[obs['px'] > 130]
gone = []
for s in P.columns:
    lv = last_dates[s]
    if lv is None:
        continue
    gone.append((s, lv))
# 近似：>130 的观测里，60 个交易日内退市的占比
# 用每行 (date, sym) 判断
sample = P.stack().reset_index()
sample.columns = ['date', 'sym', 'px']


def days_between(a, b):
    return len(P.index[(P.index > a) & (P.index <= b)])


probs = {}
for lab, lo, hi_px in (('>130', 130, 5000), ('120-130', 120, 130), ('<90', 0, 90)):
    sub = sample[(sample['px'] > lo) & (sample['px'] <= hi_px)]
    tot = 0
    hit = 0
    for _, row in sub.iloc[::20].iterrows():
        lv = last_dates.get(row['sym'])
        if lv is None:
            continue
        tot += 1
        if 0 < days_between(row['date'], lv) <= 60:
            hit += 1
    probs[lab] = dict(n=tot, gone=hit, p=hit / max(tot, 1))
out['vanish'] = probs

# 信用事件：低价组合的月度表现
low = P.where(P < 90)
# 简化：按价格分层等权组合的月度收益
for lab, cond in (('lt90', P < 90), ('90_100', (P >= 90) & (P < 100))):
    w = cond.astype(float)
    w = w.div(w.sum(axis=1), axis=0)
    r = (w.shift(1) * R).sum(axis=1)
    out['credit_' + lab] = {
        '2024-08': float((1 + r['2024-08']).prod() - 1),
        '2026': float((1 + r[r.index.year == 2026]).prod() - 1),
    }

# 当前快照
d = P.index[-1]
px = P.loc[d].dropna()
out['now'] = dict(date=str(d.date()), alive=int(len(px)), med=float(px.median()),
                  below100=float((px < 100).mean()), below90=float((px < 90).mean()),
                  above130=float((px > 130).mean()), breadth=float(above.loc[d]))

json.dump(out, open(os.path.join(ROOT, 'desk', 'cb_stats.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1)[:4000])
