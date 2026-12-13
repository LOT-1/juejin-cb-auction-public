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
def run(N,per,policy='trunc'):
    day=[]
    for dt,g0 in byd.items():
        G=g0['gap'].values; RET=g0['ret'].values
        if len(G)<5: continue
        pr=[]
        for _ in range(R):
            est=G-np.random.choice(EPS,size=len(G),replace=True)
            m=(est>=-0.12)&(est<=LIM)
            if m.sum()==0: pr.append(0.0); continue
            idx=np.where(m)[0]; idx=idx[np.argsort(est[idx])][:N]
            eg=est[idx]; gt=G[idx]; f=(gt<=LIM)
            got=np.zeros(len(idx))
            if f.sum()*per<=CAPEX:
                got[f]=per
            elif policy=='trunc':
                cash=CAPEX
                for j in np.argsort(eg):
                    if not f[j]: continue
                    use=min(per,cash)
                    if use<=1e-12: break
                    got[j]=use; cash-=use
            else:
                sc=CAPEX/(f.sum()*per); got[f]=per*sc
            pr.append((got*RET[idx]).sum())
        day.append(np.mean(pr))
    s=np.array(day)
    eq=(1+s/1e4).cumprod()
    dd=(eq/np.maximum.accumulate(eq)-1).min()
    return s.mean(), s.mean()/(s.std(ddof=1)/np.sqrt(len(s))), s.std(ddof=1), dd
print("=== 单笔仓位 = 敞口/预期成交数（N=10，限价昨收x1.000）===")
print(f"{'每单仓位':<12}{'日均bp':>8}{'t':>7}{'日波动':>8}{'年化':>9}{'最大回撤':>9}")
for per in [0.045,0.060,0.075,0.090,0.100,0.115,0.130,0.150,0.180,0.225]:
    m,tt,sd,dd=run(10,per)
    print(f"  {per*100:5.1f}%      {m:+8.2f}{tt:+7.2f}{sd:7.1f}{(1+m/1e4)**250-1:>9.1%}{dd:>9.1%}")
print("\n=== 同样扫描，N=20（截断 vs 等比压缩）===")
for N in [20]:
    for per in [0.060,0.090,0.115,0.150]:
        a=run(N,per,'trunc'); b=run(N,per,'scale')
        print(f"  每单{per*100:4.1f}%  截断 日均{a[0]:+6.2f}bp t={a[1]:+5.2f} 回撤{a[3]:+6.1%} | 等比 日均{b[0]:+6.2f}bp t={b[1]:+5.2f} 回撤{b[3]:+6.1%}")
