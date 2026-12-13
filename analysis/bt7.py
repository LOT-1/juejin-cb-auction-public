# -*- coding: utf-8 -*-
import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
np.random.seed(11)
B=r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
COST=1.0; EXPO=0.90
d=pd.read_parquet(B+r"\cbfund\daily_hist.parquet",columns=['date','open','close','pre_close','sym'])
d['date']=pd.to_datetime(d['date']); d['sym']=d['sym'].astype(str)
d=d[d['date']>='2026-07-01'].sort_values(['sym','date'])
d['pc']=d['pre_close'].fillna(d.groupby('sym')['close'].shift(1)); d=d.dropna(subset=['pc']); d=d[d['pc']>0]
d['gap']=d['open']/d['pc']-1
mn=pd.read_parquet(B+r"\hf\cb_min_all.parquet",columns=['sym','date','hhmm','o'])
mn['sym']=mn['sym'].astype(str); mn['date']=pd.to_datetime(mn['date'])
x=mn[mn['hhmm']==932][['sym','date','o']].rename(columns={'o':'x'})
df=d.merge(x,on=['sym','date'],how='inner'); df['ret']=(df['x']/df['open']-1)*1e4-COST
t=pd.read_parquet(B+r"\tick\cb_tick_5d.parquet",columns=['sym','ts','px','bp0','ap0'])
t=t[t.bp0>0].copy(); t['ts']=pd.to_datetime(t['ts']).dt.tz_localize(None)
t['date']=t['ts'].dt.normalize(); t['sec']=t['ts'].dt.hour*3600+t['ts'].dt.minute*60+t['ts'].dt.second
t['sym']=t['sym'].str.replace('.','_',regex=False)
rr=[]
for (s,dt),g in t.groupby(['sym','date'],sort=False):
    g=g.sort_values('ts'); a=g[(g['sec']<=33900)&(g['px']>0)]; mm=g[(g['sec']<=33890)&(g['bp0']>0)&(g['ap0']>0)]
    if len(a)==0 or len(mm)==0: continue
    rr.append(dict(sym=s,date=dt,mid=(mm.iloc[-1]['bp0']+mm.iloc[-1]['ap0'])/2,apx=a.iloc[-1]['px']))
q=pd.DataFrame(rr).merge(d[['sym','date','pc']],on=['sym','date'],how='left').dropna(subset=['pc'])
EPS=((q['apx']-q['mid'])/q['pc']).values
pool=df[(df['gap']>=-0.12)&(df['gap']<=0.03)]; byd={k:v for k,v in pool.groupby('date')}; R=200
def run(lo,hi,lim_k,N=10):
    day=[]
    for dt,g0 in byd.items():
        G=g0['gap'].values; RET=g0['ret'].values
        if len(G)<N: continue
        pr=[];nf=[]
        for _ in range(R):
            est=G-np.random.choice(EPS,size=len(G),replace=True)
            m=(est>=lo)&(est<=hi)
            if m.sum()==0: pr.append(0.0); nf.append(0); continue
            idx=np.where(m)[0]; idx=idx[np.argsort(est[idx])][:N]
            f=G[idx]<=lim_k-1; nf.append(int(f.sum()))
            pr.append(EXPO*RET[idx][f].sum()/N if f.sum()>0 else 0.0)
        day.append((np.mean(pr),np.mean(nf)))
    a=np.array(day); s=a[:,0]
    return s.mean(), s.mean()/(s.std(ddof=1)/np.sqrt(len(s))), a[:,1].mean()
print("=== 入选门槛扫描（组合口径，限价=昨收x1.000）===")
print(f"{'估算跳空区间':<22}{'日均bp':>9}{'t':>7}{'成交只':>7}{'年化':>9}")
best=None
for hi in [-0.004,-0.008,-0.012,-0.016,-0.020,-0.025]:
    m,tt,nf=run(-0.12,hi,1.000)
    print(f"  [-12%, {hi*100:5.1f}%]{'':<8}{m:+9.2f}{tt:+7.2f}{nf:7.1f}{(1+m/1e4)**250-1:>9.1%}")
    if best is None or m>best[0]: best=(m,hi)
print(f"  → 最优上限 {best[1]*100:.1f}%  日均{best[0]:+.2f}bp")
print("\n=== 最优门槛下限也扫（上限-1.6%）===")
for lo in [-0.120,-0.10,-0.08,-0.070,-0.060]:
    m,tt,nf=run(lo,-0.016,1.000); print(f"  下限{lo*100:5.1f}%  日均{m:+7.2f}bp t={tt:+5.2f} 成交{nf:4.1f}只 年化{(1+m/1e4)**250-1:+7.1%}")
print("\n=== 门槛与限价交互（上限-1.6%）===")
for k in [0.996,1.000,1.002,1.005]:
    m,tt,nf=run(-0.12,-0.016,k); print(f"  限价x{k:.3f} 日均{m:+7.2f}bp t={tt:+5.2f} 成交{nf:4.1f}只")
print("\n=== 上限-2.0% / 更严 ===")
for hi in [-0.020,-0.025,-0.030]:
    for k in [0.996,1.000]:
        m,tt,nf=run(-0.12,hi,k); print(f"  上限{hi*100:5.1f}% 限价x{k:.3f} 日均{m:+7.2f}bp t={tt:+5.2f} 成交{nf:4.1f}只")
print("\n=== 理想上界（可直接观测真实跳空）===")
b=df[(df['gap']>=-0.06)&(df['gap']<=-0.004)]; tp=b.sort_values('gap').groupby('date').head(10)
s=tp.groupby('date')['ret'].mean(); print(f"  日均{s.mean():+.2f}bp t={s.mean()/(s.std(ddof=1)/np.sqrt(len(s))):.2f} 年化{(1+s.mean()/1e4)**250-1:+.1%}")
