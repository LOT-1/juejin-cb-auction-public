# -*- coding: utf-8 -*-
import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
np.random.seed(11)
B=r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
COST=1.0; CAPEX=0.90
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
pool=df[(df['gap']>=-0.12)&(df['gap']<=0.03)]; byd={k:v for k,v in pool.groupby('date')}
R=200; LIM=-0.004
def run(N,mode,mult=1.0):
    """mode: eq / gapw ；weight sum = CAPEX*mult，按 est 由深到浅优先占用现金，总额封顶 CAPEX"""
    day=[]
    for dt,g0 in byd.items():
        G=g0['gap'].values; RET=g0['ret'].values
        if len(G)<5: continue
        pr=[];nf=[];dep=[]
        for _ in range(R):
            est=G-np.random.choice(EPS,size=len(G),replace=True)
            m=(est>=-0.12)&(est<=LIM)
            if m.sum()==0: pr.append(0.0); nf.append(0); dep.append(0.0); continue
            idx=np.where(m)[0]; idx=idx[np.argsort(est[idx])][:N]
            eg=est[idx]; gt=G[idx]
            if mode=='eq': raw=np.ones(len(idx))/len(idx)
            else: raw=np.maximum(0.0,-eg); raw=raw/raw.sum() if raw.sum()>0 else np.ones(len(idx))/len(idx)
            wt=raw*CAPEX*mult
            f=gt<=LIM
            o=np.argsort(eg)               # 深跳空优先占用现金
            cash=CAPEX; got=np.zeros(len(idx))
            for j in o:
                if not f[j]: continue
                use=min(wt[j],cash)
                if use<=1e-12: continue
                got[j]=use; cash-=use
            nf.append(int((got>0).sum())); dep.append(got.sum())
            pr.append((got*RET[idx]).sum())
        day.append((np.mean(pr),np.mean(nf),np.mean(dep)))
    a=np.array(day); s=a[:,0]
    return s.mean(), s.mean()/(s.std(ddof=1)/np.sqrt(len(s))), a[:,1].mean(), a[:,2].mean()
print("=== 仓位分配实验（限价=昨收x1.000，敞口上限90%）===")
print(f"{'配置':<34}{'日均bp':>8}{'t':>7}{'成交':>6}{'投入':>7}{'年化':>9}")
for nm,N,mo,mu in [('A 等权 N=10 每单9%（现行）',10,'eq',1.0),
                   ('B 超订 N=20 每单9% 现金截断',20,'eq',1.0),
                   ('C 超订 N=30 每单9% 现金截断',30,'eq',1.0),
                   ('D 等权 N=20 每单4.5%',20,'eq',0.5),
                   ('E 按|est|加权 N=10',10,'gapw',1.0),
                   ('F 超订 N=20 按|est|加权×2 截断',20,'gapw',2.0),
                   ('G 超订 N=30 按|est|加权×3 截断',30,'gapw',3.0)]:
    m,tt,nf,dp=run(N,mo,mu)
    print(f"  {nm:<32}{m:+8.2f}{tt:+7.2f}{nf:6.1f}{dp*100:6.0f}%{(1+m/1e4)**250-1:>9.1%}")
print("\n=== 超订倍数扫描（N=20 等权）===")
for mu in [0.5,0.7,1.0,1.3,1.6,2.0]:
    m,tt,nf,dp=run(20,'eq',mu); print(f"  倍数{mu:.1f}  日均{m:+7.2f}bp t={tt:+5.2f} 成交{nf:4.1f} 投入{dp*100:3.0f}%")
print("\n=== 超订倍数扫描（N=30 等权）===")
for mu in [0.5,0.8,1.0,1.3,1.6]:
    m,tt,nf,dp=run(30,'eq',mu); print(f"  倍数{mu:.1f}  日均{m:+7.2f}bp t={tt:+5.2f} 成交{nf:4.1f} 投入{dp*100:3.0f}%")
