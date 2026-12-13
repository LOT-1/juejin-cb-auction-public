# -*- coding: utf-8 -*-
import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
np.random.seed(20261213)
B=r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
COST=1.0  # bp 单次往返 万0.5*2

# ---------- 1. tick 侧：mid@09:24:50 与 竞价价 ----------
t=pd.read_parquet(B+r"\tick\cb_tick_5d.parquet")
t=t[t.bp0>0].copy()
t['ts']=pd.to_datetime(t['ts']).dt.tz_localize(None); t['date']=t['ts'].dt.normalize()
t['sec']=t['ts'].dt.hour*3600+t['ts'].dt.minute*60+t['ts'].dt.second
t['sym']=t['sym'].str.replace('.','_',regex=False)
rows=[]
for (sym,dt),g in t.groupby(['sym','date'],sort=False):
    g=g.sort_values('ts')
    a=g[(g['sec']<=33900)&(g['px']>0)]
    mm=g[(g['sec']<=33890)&(g['bp0']>0)&(g['ap0']>0)]
    ex=g[(g['sec']>=34260)&(g['sec']<=34290)&(g['bp0']>0)]
    if len(a)==0 or len(mm)==0 or len(ex)==0: continue
    lo=mm.iloc[-1]
    rows.append(dict(sym=sym,date=dt,mid=(lo['bp0']+lo['ap0'])/2,apx=a.iloc[-1]['px'],
                     spr=(lo['ap0']-lo['bp0'])/lo['bp0']*1e4 if lo['bp0']>0 else np.nan,
                     xbp=ex.iloc[-1]['bp0']))
x=pd.DataFrame(rows)
print(f"tick 有效券日 {len(x)}  覆盖 {x['sym'].nunique()} 只 {x['date'].nunique()} 日")

# ---------- 2. 日线 open 交叉验证 ----------
d=pd.read_parquet(B+r"\cbfund\daily_hist.parquet",columns=['date','open','close','pre_close','sym'])
d['date']=pd.to_datetime(d['date']); d=d.sort_values(['sym','date'])
d['pc']=d['pre_close'].fillna(d.groupby('sym')['close'].shift(1))
d=d.dropna(subset=['pc'])
d['gap_open']=d['open']/d['pc']-1
v=x.merge(d[['sym','date','open','pc','gap_open']],on=['sym','date'],how='left')
v=v.dropna(subset=['pc'])
v['gap_tick']=v['apx']/v['pc']-1
v['gap_mid']=v['mid']/v['pc']-1
v['dev']=v['apx']/v['open']-1
print(f"\n=== 交叉验证：tick竞价价 vs 日线open （{len(v)} 券日）===")
print(f"  价差均值 {1e4*v['dev'].mean():+.2f}bp  中位 {1e4*v['dev'].median():+.2f}bp  |偏差|>20bp 占比 {100*(v['dev'].abs()>0.002).mean():.1f}%")
print(f"  gap_tick 均值 {100*v['gap_tick'].mean():+.3f}%   gap_open 均值 {100*v['gap_open'].mean():+.3f}%")

# ---------- 3. 漂移：无条件 vs 条件 ----------
v['err']=v['gap_tick']-v['gap_mid']
sel=v[(v['gap_mid']>=-0.060)&(v['gap_mid']<=-0.004)]
print(f"\n=== 漂移分解：err = 真实竞价跳空 − 中价估算跳空 ===")
def tt(s): return s.mean()/(s.std(ddof=1)/np.sqrt(len(s))) if len(s)>2 else np.nan
print(f"  无条件(全部 {len(v)} 券日): 均值 {1e4*v['err'].mean():+.2f}bp  中位 {1e4*v['err'].median():+.2f}bp  t={tt(v['err']):.2f}  sd={1e4*v['err'].std():.0f}bp")
print(f"  条件(选中 {len(sel)} 券日): 均值 {1e4*sel['err'].mean():+.2f}bp  中位 {1e4*sel['err'].median():+.2f}bp  t={tt(sel['err']):.2f}")
print(f"  gap_mid 全样本均值 {1e4*v['gap_mid'].mean():+.1f}bp  gap_tick {1e4*v['gap_tick'].mean():+.1f}bp  → 全市场无系统性偏移量 {1e4*(v['gap_tick'].mean()-v['gap_mid'].mean()):+.1f}bp")
# 截断假象检验：打乱配对后按同一规则筛选，看条件均值是否同样抬升
bias=[]
for _ in range(500):
    sh=v['err'].sample(frac=1,replace=False).values
    gm=v['gap_mid'].values
    m=(gm>=-0.060)&(gm<=-0.004)
    bias.append(sh[m].mean())
bias=np.array(bias)
print(f"  置换零模型(打乱err与券的对应关系 500 次): 条件均值 {1e4*bias.mean():+.2f}bp  [2.5%, 97.5%]=[{1e4*np.percentile(bias,2.5):+.1f}, {1e4*np.percentile(bias,97.5):+.1f}]bp")
print(f"  → 纯截断能解释 {1e4*bias.mean():+.1f}bp，实测 {1e4*sel['err'].mean():+.1f}bp，超出部分 {1e4*(sel['err'].mean()-bias.mean()):+.1f}bp")

