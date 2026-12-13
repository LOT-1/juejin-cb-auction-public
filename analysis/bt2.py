# -*- coding: utf-8 -*-
import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
np.random.seed(7)
B=r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
COST=1.0

# 日线 + 0931
d=pd.read_parquet(B+r"\cbfund\daily_hist.parquet",columns=['date','open','close','pre_close','sym','amt'])
d['date']=pd.to_datetime(d['date']); d['sym']=d['sym'].astype(str)
d=d[d['date']>='2026-07-01'].sort_values(['sym','date'])
d['pc']=d['pre_close'].fillna(d.groupby('sym')['close'].shift(1))
d=d.dropna(subset=['pc']); d=d[d['pc']>0]
d['gap']=d['open']/d['pc']-1
mn=pd.read_parquet(B+r"\hf\cb_min_all.parquet",columns=['sym','date','hhmm','o'])
mn['sym']=mn['sym'].astype(str); mn['date']=pd.to_datetime(mn['date'])
e=mn[mn['hhmm']==931][['sym','date','o']].rename(columns={'o':'x'})
df=d.merge(e,on=['sym','date'],how='inner')
df['ret']=(df['x']/df['open']-1)*1e4-COST
print(f"样本 {len(df)} 券日  {df['sym'].nunique()} 只  {df['date'].nunique()} 日  {df['date'].min().date()}~{df['date'].max().date()}")

# ---------- 3. 真实跳空 → 收益曲线 ----------
print("\n=== 真实竞价跳空 分档：买在竞价、卖在09:31，净收益(bp) ===")
bins=[-1,-0.03,-0.02,-0.015,-0.01,-0.006,-0.004,-0.002,0,0.002,0.01,2]
lab=['<-3%','-3~-2%','-2~-1.5%','-1.5~-1%','-1~-0.6%','-0.6~-0.4%','-0.4~-0.2%','-0.2~0%','0~0.2%','0.2~1%','>1%']
df['bk']=pd.cut(df['gap'],bins=bins,labels=lab)
g=df.groupby('bk',observed=True)['ret'].agg(['count','mean',lambda s:s.mean()/(s.std(ddof=1)/np.sqrt(len(s)))])
g.columns=['n','净bp','t']
print(g.round(2).to_string())

# ---------- 4. 基准复现 ----------
base=df[(df['gap']>=-0.06)&(df['gap']<=-0.004)].copy()
print(f"\n=== 基准复现：真实跳空∈[-6%,-0.4%]，每日按跳空最深取10只 ===")
top=base.sort_values('gap').groupby('date').head(10)
print(f"  日均持仓 {top.groupby('date').size().mean():.1f} 只   日均收益 {top.groupby('date')['ret'].mean().mean():+.2f}bp")
ds=top.groupby('date')['ret'].mean()
print(f"  日序列 t={ds.mean()/(ds.std(ddof=1)/np.sqrt(len(ds))):.2f}  n={len(ds)}日  年化 {(1+ds.mean()/1e4)**250-1:+.1%}")

# ---------- 5. 两版限价模拟（bootstrap ε） ----------
t=pd.read_parquet(B+r"\tick\cb_tick_5d.parquet",columns=['sym','ts','px','bp0','ap0'])
t=t[t.bp0>0].copy(); t['ts']=pd.to_datetime(t['ts']).dt.tz_localize(None)
t['date']=t['ts'].dt.normalize(); t['sec']=t['ts'].dt.hour*3600+t['ts'].dt.minute*60+t['ts'].dt.second
t['sym']=t['sym'].str.replace('.','_',regex=False)
rr=[]
for (s,dt),gg in t.groupby(['sym','date'],sort=False):
    gg=gg.sort_values('ts')
    a=gg[(gg['sec']<=33900)&(gg['px']>0)]; mm=gg[(gg['sec']<=33890)&(gg['bp0']>0)&(gg['ap0']>0)]
    if len(a)==0 or len(mm)==0: continue
    rr.append(dict(sym=s,date=dt,mid=(mm.iloc[-1]['bp0']+mm.iloc[-1]['ap0'])/2,apx=a.iloc[-1]['px']))
q=pd.DataFrame(rr).merge(d[['sym','date','pc']],on=['sym','date'],how='left').dropna(subset=['pc'])
EPS=((q['apx']-q['mid'])/q['pc']).values
print(f"\n估算误差样本 n={len(EPS)}  均值 {1e4*EPS.mean():+.1f}bp  sd {1e4*EPS.std():.0f}bp")

pool=df[(df['gap']>=-0.09)&(df['gap']<=0.03)].copy()
dates=sorted(pool['date'].unique()); byd={k:v for k,v in pool.groupby('date')}
def sim(cap,eps,reps=200):
    out=[]
    for _ in range(reps):
        dr=[];nf=[]
        for dt in dates:
            g0=byd[dt]
            if len(g0)<10: continue
            ep=np.random.choice(eps,size=len(g0),replace=True)
            est=g0['gap'].values+ep
            m=(est>=-0.060)&(est<=-0.004)
            if m.sum()==0: dr.append(0.0); nf.append(0); continue
            idx=np.where(m)[0]
            idx=idx[np.argsort(est[idx])][:10]
            gt=g0['gap'].values[idx]
            if cap is None: lim=np.full(len(idx),-0.004)
            else: lim=np.minimum(0.0,(1+est[idx])*(1+cap)-1)
            f=gt<=lim
            nf.append(int(f.sum()))
            dr.append(g0['ret'].values[idx][f].mean() if f.sum()>0 else 0.0)
        out.append((np.mean(dr),np.mean(nf),np.mean(np.array(nf)>0)))
    o=np.array(out)
    return o[:,0].mean(),o[:,0].std(),o[:,1].mean(),o[:,2].mean()
for nm,eps in [('保守(ε去均值:',EPS-EPS.mean()),('实测(ε原样:',EPS)]:
    a1=sim(None,eps); a2=sim(0.007,eps)
    print(f"\n--- {nm} 均值归零) 场景 ---" if nm.startswith('保守') else f"\n--- {nm} 含5日市场漂移) 场景 ---")
    print(f"  v19.2 限价=昨收x0.996 : 日均 {a1[0]:+.2f}bp  成交 {a1[2]:.0f}只/日  有成交天数占比 {a1[3]*100:.0f}%")
    print(f"  v19.3 限价=min(昨收,中价x1.007): 日均 {a2[0]:+.2f}bp  成交 {a2[2]:.0f}只/日  有成交天数占比 {a2[3]*100:.0f}%")
print("\n=== cap 扫描（实测 ε 场景）===")
for cap in [0.0,0.002,0.004,0.006,0.007,0.009,0.012,0.020]:
    r=sim(cap,EPS,reps=120)
    print(f"  cap={cap*100:4.1f}%  日均 {r[0]:+6.2f}bp  成交 {r[2]:4.1f}只/日")

