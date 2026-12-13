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
df=d.merge(x,on=['sym','date'],how='inner')
df['ret']=(df['x']/df['open']-1)*1e4-COST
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
print(f"ε = 真实跳空 − 估算跳空 : n={len(EPS)} 均值{1e4*EPS.mean():+.1f}bp sd{1e4*EPS.std():.0f}bp")

pool=df[(df['gap']>=-0.09)&(df['gap']<=0.03)]
byd={k:v for k,v in pool.groupby('date')}
R=200
def run(cap,N,eps):
    day=[]
    for dt,g0 in byd.items():
        G=g0['gap'].values; RET=g0['ret'].values
        if len(G)<N: N_=len(G)
        else: N_=N
        pr=[];nf=[]
        for _ in range(R):
            est=G-np.random.choice(eps,size=len(G),replace=True)   # 正确符号
            m=(est>=-0.060)&(est<=-0.004)
            if m.sum()==0: pr.append(0.0); nf.append(0); continue
            idx=np.where(m)[0]; idx=idx[np.argsort(est[idx])][:N_]
            gt=G[idx]; eg=est[idx]
            lim=np.full(len(idx),-0.004) if cap is None else np.minimum(0.0,(1+eg)*(1+cap)-1)
            f=gt<=lim; nf.append(int(f.sum()))
            # 每单 1/N 仓位，未成交则空仓
            pr.append(EXPO*RET[idx][f].sum()/N_ if f.sum()>0 else 0.0)
        day.append((np.mean(pr),np.mean(nf)))
    a=np.array(day)
    s=a[:,0]; tt=s.mean()/(s.std(ddof=1)/np.sqrt(len(s)))
    return s.mean(),tt,a[:,1].mean(),len(s)
print("\n=== 组合口径（每单 1/N 仓位、总敞口90%、未成交部分空仓）===")
print(f"{'配置':<28}{'日均bp':>9}{'t':>7}{'成交只/日':>10}{'年化':>10}")
cfg=[('v19.2  N=10 限价x0.996',None,10),('v19.3  N=10 限价x1.007',0.007,10)]
for nm,c,N in cfg:
    m,tt,nf,nd=run(c,N,EPS); print(f"{nm:<28}{m:+9.2f}{tt:+7.2f}{nf:10.1f}{(1+m/1e4)**250-1:>10.1%}")
print("\n=== cap 扫描（组合口径，N=10）===")
best=None
for c in [0.0,0.002,0.003,0.004,0.005,0.006,0.007,0.009,0.012]:
    m,tt,nf,nd=run(c,10,EPS)
    print(f"  cap={c*100:4.1f}%  日均{m:+7.2f}bp  t={tt:+5.2f}  成交{nf:4.1f}只  年化{(1+m/1e4)**250-1:+7.1%}")
    if best is None or m>best[0]: best=(m,c)
print(f"  → 最优 cap={best[1]*100:.1f}%  日均{best[0]:+.2f}bp")
print("\n=== 对照：加宽候选数（不抬限价）===")
for N in [10,15,20,30]:
    m,tt,nf,nd=run(None,N,EPS); print(f"  v19.2限价 N={N:<3} 日均{m:+7.2f}bp t={tt:+5.2f} 成交{nf:4.1f}只 年化{(1+m/1e4)**250-1:+7.1%}")
print("\n=== 稳健性：ε去均值（只留结构性截断，剔除5日市场漂移）===")
E0=EPS-EPS.mean()
for nm,c in [('v19.2',None),('v19.3',0.007),('cap=0.4%',0.004)]:
    m,tt,nf,nd=run(c,10,E0); print(f"  {nm:<9} 日均{m:+7.2f}bp t={tt:+5.2f} 成交{nf:4.1f}只")
