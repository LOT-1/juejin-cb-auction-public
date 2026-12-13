# -*- coding: utf-8 -*-
"""验证：09:23:30 的 bid/ask 中价，能否替代缺失的指示价，预判 09:25 开盘跳空。"""
import io, json, sys
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

AUDIT = r'C:\Users\user\掘金\logs\cb_auction_audit.jsonl'
DAILY = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\cbfund\daily_hist.parquet'

rows = [json.loads(l) for l in io.open(AUDIT, encoding='utf-8') if l.strip()]
q = [r for r in rows if r.get('kind') == 'quote']
print('audit 记录 %d 条，quote %d 条，时间戳 %s' % (len(rows), len(q), q[0].get('t') if q else '-'))

df = pd.DataFrame(q)
df['bid'] = pd.to_numeric(df['bid'], errors='coerce')
df['ask'] = pd.to_numeric(df['ask'], errors='coerce')
df['pre_close'] = pd.to_numeric(df['pre_close'], errors='coerce')
df['price'] = pd.to_numeric(df['price'], errors='coerce')
print('price 有值(非空):', int(df['price'].notna().sum()))
print('price 等于昨收:', int((abs(df['price'] - df['pre_close']) < 1e-6).sum()), '/', len(df))
print('bid/ask 双方有值:', int(((df['bid'] > 0) & (df['ask'] > 0)).sum()), '/', len(df))

df['mid'] = np.where((df['bid'] > 0) & (df['ask'] > 0), (df['bid'] + df['ask']) / 2.0, np.nan)
df['gap_mid'] = df['mid'] / df['pre_close'] - 1.0

d = pd.read_parquet(DAILY, columns=['sym', 'date', 'open', 'pre_close'])
d['date'] = pd.to_datetime(d['date'])
last = d['date'].max()
print('daily_hist 最新日期:', last.date(), ' 行数', len(d))
today = d[d['date'] == last].copy()
today['gap_open'] = today['open'] / today['pre_close'] - 1.0
print('今日标的数:', len(today), ' 样例 sym:', today['sym'].head(3).tolist())

# sym 对齐
def norm(s):
    s = str(s)
    return s.replace('_', '.')

today['k'] = today['sym'].map(norm)
df['k'] = df['symbol'].map(norm)
m = df.merge(today[['k', 'gap_open', 'open', 'pre_close']], on='k', how='inner', suffixes=('', '_d'))
print('可对齐标的:', len(m))

v = m.dropna(subset=['gap_mid', 'gap_open']).copy()
print('有效样本:', len(v))
if len(v) > 10:
    v['err'] = v['gap_mid'] - v['gap_open']
    print('gap 相关性: %.4f' % v['gap_mid'].corr(v['gap_open']))
    print('MAE: %.4f%%   中位绝对误差: %.4f%%' % (v['err'].abs().mean() * 100, v['err'].abs().median() * 100))
    print('|误差|<=0.2pp 占比: %.1f%%' % ((v['err'].abs() <= 0.002).mean() * 100))
    print('|误差|<=0.5pp 占比: %.1f%%' % ((v['err'].abs() <= 0.005).mean() * 100))

    # 去横截面中位数后，闸门区间 [-6%, -0.8%] 的入选一致性
    mm = v['gap_mid'].median(); mo = v['gap_open'].median()
    v['sel_mid'] = ((v['gap_mid'] - mm) >= -0.060) & ((v['gap_mid'] - mm) <= -0.008)
    v['sel_open'] = ((v['gap_open'] - mo) >= -0.060) & ((v['gap_open'] - mo) <= -0.008)
    inter = int((v['sel_mid'] & v['sel_open']).sum())
    print('中位: mid %.4f%% / open %.4f%%' % (mm * 100, mo * 100))
    print('闸门内: 用mid %d 只, 用open %d 只, 重合 %d 只'
          % (int(v['sel_mid'].sum()), int(v['sel_open'].sum()), inter))
    if v['sel_mid'].sum():
        print('mid 选中里真开盘也在闸门的比例: %.1f%%'
              % (inter / v['sel_mid'].sum() * 100))
    print('')
    print('误差最大的 5 只:')
    for _, r in v.reindex(v['err'].abs().sort_values(ascending=False).index).head(5).iterrows():
        print('  %-14s mid %+.3f%%  open %+.3f%%  err %+.3fpp'
              % (r['k'], r['gap_mid'] * 100, r['gap_open'] * 100, r['err'] * 100))
