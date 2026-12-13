# -*- coding: utf-8 -*-
import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
np.random.seed(7)
B=r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
COST=1.0
d=pd.read_parquet(B+r"\cbfund\daily_hist.parquet",columns=['date','open','close','pre_close','sym','amt'])
d['date']=pd.to_datetime(d['date']); d['sym']=d['sym'].astype(str)
d=d[d['date']>='2026-07-01'].sort_values(['sym','date'])
d['pc']=d['pre_close'].fillna(d.groupby('sym')['close'].shift(1))
d=d.dropna(subset=['pc']); d=d[d['pc']>0]
d['gap']=d['open']/d['pc']-1
mn=pd.read_parquet(B+r"\hf\cb_min_all.parquet",columns=['sym','date','hhmm','o'])
mn['sym']=mn['sym'].astype(str); mn['date']=pd.to_datetime(mn['date'])
e=mn[mn['hhmm']==932][['sym','date','o']].rename(columns={'o':'x'})
df=d.merge(e,on=['sym','date'],how='inner')
df['ret']=(df['x']/df['open']-1)*1e4-COST
print(f"样本 {len(df)} 券日 {df['sym'].nunique()} 只 {df['date'].nunique()} 日  全样本均值 {df['ret'].mean():+.2f}bp")

bins=[-1,-0.03,-0.02,-0.015,-0.01,-0.006,-0.004,-0.002,0,0.002,0.01,2]
lab=['<-3%','-3~-2%','-2~-1.5%','-1.5~-1%','-1~-0.6%','-0.6~-0.4%','-0.4~-0.2%','-0.2~0%','0~0.2%','0.2~1%','>1%']
df['bk']=pd.cut(df['gap'],bins=bins,labels=lab)
print("\n=== 真实竞价跳空 分档：买竞价、卖09:31，净收益(bp) ===")
r=[]
for k,g in df.groupby('bk',observed=True):
    r.append((k,len(g),g['ret'].mean(),g['ret'].mean()/(g['ret'].std(ddof=1)/np.sqrt(len(g)))))
for k,n,m,tv in r: print(f"  {k:<12} n={n:5d}  净 {m:+7.2f}bp  t={tv:+6.2f}")

base=df[(df['gap']>=-0.06)&(df['gap']<=-0.004)]
top=base.sort_values('gap').groupby('date').head(10)
ds=top.groupby('date')['ret'].mean()
print(f"\n=== 基准（真实跳空选券、理想全成交）===")
print(f"  日均 {top.groupby('date').size().mean():.1f}只  日均 {ds.mean():+.2f}bp  t={ds.mean()/(ds.std(ddof=1)/np.sqrt(len(ds))):.2f}  n={len(ds)}日  年化 {(1+ds.mean()/1e4)**250-1:+.1%}")
for lo,hi,nm in [(-0.004,0,'v19.3新增:marginal -0.4~0%'),(-0.004,-0.002,'  其中 -0.4~-0.2%'),(-0.002,0,'  其中 -0.2~0%')]:
    z=df[(df['gap']>=lo)&(df['gap']<hi)]
    if len(z)>3: print(f"  {nm}: n={len(z)} 净 {z['ret'].mean():+.2f}bp t={z['ret'].mean()/(z['ret'].std(ddof=1)/np.sqrt(len(z))):.2f}")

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
print(f"\n估算误差 n={len(EPS)} 均值{1e4*EPS.mean():+.1f}bp sd{1e4*EPS.std():.0f}bp")

pool=df[(df['gap']>=-0.09)&(df['gap']<=0.03)].copy()
byd={k:v for k,v in pool.groupby('date')}
def sim(cap,eps,reps=200):
    D=[];N=[];H=[]
    for _ in range(reps):
        dr=[];nf=[]
        for dt,g0 in byd.items():
            if len(g0)<10: continue
            est=g0['gap'].values+np.random.choice(eps,size=len(g0),replace=True)
            m=(est>=-0.060)&(est<=-0.004)
            if m.sum()==0: dr.append(0.0); nf.append(0); continue
            idx=np.where(m)[0]; idx=idx[np.argsort(est[idx])][:10]
            gt=g0['gap'].values[idx]
            lim=np.full(len(idx),-0.004) if cap is None else np.minimum(0.0,(1+est[idx])*(1+cap)-1)
            f=gt<=lim; nf.append(int(f.sum()))
            dr.append(g0['ret'].values[idx][f].mean() if f.sum()>0 else 0.0)
        D.append(np.mean(dr)); N.append(np.mean(nf)); H.append(np.mean(np.array(nf)>0))
    return np.mean(D),np.mean(N),np.mean(H)
for nm,eps in [('保守 ε去均值(只留结构性截断)',EPS-EPS.mean()),('实测 ε原样(含5日市场漂移)',EPS)]:
    a=sim(None,eps); b=sim(0.007,eps)
    print(f"\n--- {nm} ---")
    print(f"  v19.2 昨收x0.996        : 日均{a[0]:+6.2f}bp 成交{a[1]:4.1f}只/日 有成交日占比{a[2]*100:.0f}%")
    print(f"  v19.3 min(昨收,中价x1.007): 日均{b[0]:+6.2f}bp 成交{b[1]:4.1f}只/日 有成交日占比{b[2]*100:.0f}%")
print("\n=== cap 扫描（实测ε, 120次）===")
for cap in [0.0,0.002,0.004,0.006,0.007,0.009,0.012,0.020]:
    z=sim(cap,EPS,reps=120); print(f"  cap={cap*100:4.1f}%  日均{z[0]:+6.2f}bp  成交{z[1]:4.1f}只")
