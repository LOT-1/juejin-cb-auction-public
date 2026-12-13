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

t=pd.read_parquet(B+r"\tick\cb_tick_5d.parquet")
t=t[t.bp0>0].copy(); t['ts']=pd.to_datetime(t['ts']).dt.tz_localize(None)
t['date']=t['ts'].dt.normalize(); t['sec']=t['ts'].dt.hour*3600+t['ts'].dt.minute*60+t['ts'].dt.second
t['sym']=t['sym'].str.replace('.','_',regex=False)
BQ=['bp%d'%i for i in range(5)]; AQ=['ap%d'%i for i in range(5)]
BV=['bv%d'%i for i in range(5)]; AV=['av%d'%i for i in range(5)]
rr=[]
for (s,dt),g in t.groupby(['sym','date'],sort=False):
    g=g.sort_values('ts'); a=g[(g['sec']<=33900)&(g['px']>0)]
    m=g[(g['sec']<=33890)&(g['bp0']>0)&(g['ap0']>0)]
    if len(a)==0 or len(m)==0: continue
    z=m.iloc[-1]
    sb=z[BV].sum(); sa=z[AV].sum()
    rr.append(dict(sym=s,date=dt,mid=(z['bp0']+z['ap0'])/2,apx=a.iloc[-1]['px'],
        imb=(sb-sa)/(sb+sa) if sb+sa>0 else 0.0, imb1=(z['bv0']-z['av0'])/(z['bv0']+z['av0']) if z['bv0']+z['av0']>0 else 0.0,
        spr=(z['ap0']-z['bp0'])/z['bp0']*1e4, depth=np.log1p(sb+sa),
        bslope=(z[BV].values*np.arange(5)).sum()/sb if sb>0 else 0.0))
q=pd.DataFrame(rr).merge(d[['sym','date','pc']],on=['sym','date'],how='left').dropna(subset=['pc'])
q['est']=q['mid']/q['pc']-1; q['gt']=q['apx']/q['pc']-1; q['eps']=q['gt']-q['est']

print("=== A. 能否用 09:24:50 盘口预测误差 ε ？（日内去均值后横截面回归）===")
F=['imb','imb1','spr','depth','bslope','est']
Z=q.copy()
for c in ['eps']+F: Z[c]=Z[c]-Z.groupby('date')[c].transform('mean')
def ols(X,Y):
    X=np.column_stack([np.ones(len(X))]+[X[c].values for c in F]); b,*_=np.linalg.lstsq(X,Y.values,rcond=None)
    yh=X@b; r2=1-((Y.values-yh)**2).sum()/((Y.values-Y.values.mean())**2).sum(); return b,r2
b,r2=ols(Z,Z['eps'])
print(f"  全模型 R²={r2:.3f}  n={len(Z)}  系数:"+'  '.join(f"{k}={v*1e4:+.1f}bp" for k,v in zip(['const']+F,b)))
for f in F:
    c=np.corrcoef(Z[f],Z['eps'])[0,1]; tt=c*np.sqrt((len(Z)-2)/(1-c**2))
    print(f"    {f:<8} 相关{c:+.3f}  t={tt:+.2f}")
# 样本外：按日期前后各半
dts=sorted(Z['date'].unique()); tr=Z[Z['date'].isin(dts[:3])]; te=Z[Z['date'].isin(dts[3:])]
bt_,_=ols(tr,tr['eps'])
Xs=np.column_stack([np.ones(len(te))]+[te[c].values for c in F]); ph=Xs@bt_
r2o=1-((te['eps'].values-ph)**2).sum()/((te['eps'].values-te['eps'].mean())**2).sum()
print(f"  样本外（前3日拟合→后2日） R²={r2o:.3f}  预测/真实 标准差比={ph.std()/te['eps'].std():.2f}")

print("\n=== B. 三种限价口径 vs 组合收益（每单1/10、敞口90%）===")
EPS=q['eps'].values
pool=df[(df['gap']>=-0.09)&(df['gap']<=0.03)]; byd={k:v for k,v in pool.groupby('date')}; R=200
def run(mode,k):
    day=[]
    for dt,g0 in byd.items():
        G=g0['gap'].values; RET=g0['ret'].values
        if len(G)<10: continue
        pr=[];nf=[]
        for _ in range(R):
            est=G-np.random.choice(EPS,size=len(G),replace=True)
            m=(est>=-0.060)&(est<=-0.004)
            if m.sum()==0: pr.append(0.0); nf.append(0); continue
            idx=np.where(m)[0]; idx=idx[np.argsort(est[idx])][:10]
            gt=G[idx]; eg=est[idx]
            lim=np.full(len(idx),-0.004) if mode=='flat' and k==0 else None
            if mode=='flat': lim=np.full(len(idx),k-1)
            if mode=='rel': lim=np.minimum(0.0,(1+eg)*(1+k)-1)
            if mode=='abs': lim=np.full(len(idx),k)
            f=gt<=lim; nf.append(int(f.sum()))
            pr.append(EXPO*RET[idx][f].sum()/10 if f.sum()>0 else 0.0)
        day.append((np.mean(pr),np.mean(nf)))
    a=np.array(day); s=a[:,0]
    return s.mean(), s.mean()/(s.std(ddof=1)/np.sqrt(len(s))), a[:,1].mean()
print(f"{'口径':<26}{'日均bp':>8}{'t':>7}{'成交':>6}{'年化':>9}")
for nm,mo,k in [('v19.2 扁平静态 昨收x0.996','flat',0.996),('扁平静态 昨收x0.998','flat',0.998),
                ('扁平静态 昨收x1.000','flat',1.000),('扁平静态 昨收x1.002','flat',1.002),
                ('v19.3 相对估值 x1.007','rel',0.007),('相对估值 x1.012','rel',0.012),('相对估值 x1.020','rel',0.020)]:
    m,tt,nf=run(mo,k); print(f"  {nm:<24}{m:+8.2f}{tt:+7.2f}{nf:6.1f}{(1+m/1e4)**250-1:>9.1%}")
