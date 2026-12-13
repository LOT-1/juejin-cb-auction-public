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
R=200
def run(N,prem):
    """总下单额固定 CAPEX，均分 N 单；成交条件 gt<=prem（现金冻结，不存在超订）"""
    per=CAPEX/N; day=[];dep=[]
    for dt,g0 in byd.items():
        G=g0['gap'].values; RET=g0['ret'].values
        if len(G)<N: continue
        pr=[];dp=[]
        for _ in range(R):
            est=G-np.random.choice(EPS,size=len(G),replace=True)
            m=(est>=-0.12)&(est<=-0.004)
            if m.sum()==0: pr.append(0.0); dp.append(0.0); continue
            idx=np.where(m)[0]; idx=idx[np.argsort(est[idx])][:N]
            f=G[idx]<=prem
            got=f.astype(float)*per
            pr.append((got*RET[idx]).sum()); dp.append(got.sum())
        day.append(np.mean(pr)); dep.append(np.mean(dp))
    s=np.array(day); eq=(1+s/1e4).cumprod(); dd=(eq/np.maximum.accumulate(eq)-1).min()
    return s.mean(), s.mean()/(s.std(ddof=1)/np.sqrt(len(s))), s.std(ddof=1), np.mean(dep), dd
print("=== 总下单额固定90%，只改分成几单（限价=昨收x1.000）===")
print(f"{'N':>3}{'每单':>7}{'日均bp':>9}{'t':>7}{'日波动':>8}{'投入率':>8}{'年化':>9}{'回撤':>8}")
best=None
for N in [3,4,5,6,7,8,10,12,15]:
    m,tt,sd,dp,dd=run(N,0.0)
    print(f"{N:>3}{90/N:>6.1f}%{m:+9.2f}{tt:+7.2f}{sd:8.1f}{dp*100:7.0f}%{(1+m/1e4)**250-1:>9.1%}{dd:>8.1%}")
    if best is None or m>best[0]: best=(m,N,tt,dp,dd)
print(f"  → 最优 N={best[1]}  日均{best[0]:+.2f}bp t={best[2]:+.2f} 投入{best[3]*100:.0f}% 回撤{best[4]:+.1%}")
print("\n=== 交互：限价溢价 × N ===")
for prem in [0.0,0.002,0.004]:
    row=[]
    for N in [5,6,8,10]:
        m,tt,sd,dp,dd=run(N,prem); row.append(f"N={N}:{m:+6.2f}(投入{dp*100:.0f}%)")
    print(f"  限价昨收x{1+prem:.3f}  "+'  '.join(row))
print("\n=== 对照：现行 N=10 限价昨收x0.996 ===")
m,tt,sd,dp,dd=run(10,-0.004)
print(f"  日均{m:+.2f}bp t={tt:+.2f} 投入{dp*100:.0f}% 年化{(1+m/1e4)**250-1:+.1%} 回撤{dd:+.1%}")
