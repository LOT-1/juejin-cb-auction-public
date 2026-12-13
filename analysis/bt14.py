import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
df=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet")
df['d']=df.ts.dt.date
df['sec']=df.ts.dt.hour*3600+df.ts.dt.minute*60+df.ts.dt.second
T=lambda h,m,s=0: h*3600+m*60+s

dh=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\cbfund\daily_hist.parquet",columns=['date','sym','pre_close'])
dh['code']=dh.sym.astype(str).str.extract(r'(\d{6})')[0]
dh['d']=pd.to_datetime(dh.date).dt.date
dh=dh.dropna(subset=['code','pre_close']).drop_duplicates(['code','d'])

rows=[]
for (s,d),g in df.groupby(['sym','d'],sort=False):
    g=g.sort_values('sec')
    pos=g[g.px>0]
    if pos.empty: continue
    final=float(pos.iloc[0].px)
    pre=g[g.bp0>0]
    def ref(t):
        w=pre[pre.sec<=t]
        return float(w.iloc[-1].bp0) if len(w) else np.nan
    ex=g[(g.sec>=T(9,31))&(g.px>0)]
    ex2=g[(g.sec>=T(9,32))&(g.px>0)]
    rows.append(dict(sym=s,d=d,final=final,
                     e52=ref(T(9,24,52)),e58=ref(T(9,24,58)),
                     ex931=float(ex.iloc[0].px) if len(ex) else np.nan,
                     ex932=float(ex2.iloc[0].px) if len(ex2) else np.nan))
t=pd.DataFrame(rows)
t['code']=t.sym.str.replace(r'^(SHSE|SZSE)\.','',regex=True)
t=t.merge(dh[['code','d','pre_close']],on=['code','d'],how='left').dropna(subset=['pre_close'])
t['true_gap']=t.final/t.pre_close-1
t['g52']=t.e52/t.pre_close-1
t['g58']=t.e58/t.pre_close-1
t['filled']=t.final<=t.pre_close
COST=0.0001
print("券日=%d  可成交(竞价价<=昨收)=%d (%.1f%%)"%(len(t),t.filled.sum(),t.filled.mean()*100))

def bt(gapcol,thr,N=6,excol='ex931'):
    daily=[]
    for d,g in t.groupby('d'):
        c=g[(g[gapcol]<=thr)&g.filled&g[excol].notna()].sort_values(gapcol).head(N)
        r=(c[excol]/c.final-1-COST) if len(c) else pd.Series(dtype=float)
        daily.append((d,len(c),float(r.sum())*0.9/N if len(c) else 0.0,float(r.mean()) if len(c) else np.nan,float(r.sum())))
    dfx=pd.DataFrame(daily,columns=['d','n','port','tr','sum'])
    mu=dfx.port.mean()*10000; sd=dfx.port.std(ddof=1)*10000
    tt=mu/sd*np.sqrt(len(dfx)) if sd>0 else np.nan
    return dfx,mu,sd,tt

print("\n=== 可执行回测（估算选券 + 昨收限价 + 09:31出场 + 1bp成本，N=6，总仓90%）===")
print("口径                          成交数  日收益bp   t值    日均笔  单笔bp")
for lab,col in [('09:24:52估算','g52'),('09:24:58估算','g58')]:
    for thr in [-0.004,-0.009,-0.015]:
        dfx,mu,sd,tt=bt(col,thr)
        ntr=dfx.sum().n; trm=dfx.tr.mean()*10000
        print("%-14s 门槛%5.1f%%   %4d   %+7.2f  %+6.2f   %5.1f   %+6.2f"
              %(lab,thr*100,ntr,mu,tt,dfx.n.mean(),trm))

print("\n=== 同口径对照：用真实跳空选券（不可实现，仅作本样本上界）===")
for thr in [-0.004,-0.009]:
    dfx,mu,sd,tt=bt('true_gap',thr)
    print("真实跳空 门槛%5.1f%%        %4d   %+7.2f  %+6.2f   %5.1f   %+6.2f"
          %(thr*100,dfx.sum().n,mu,tt,dfx.n.mean(),dfx.tr.mean()*10000))

print("\n=== 09:24:58估算口径 逐日明细（门槛-0.4%）===")
dfx,mu,sd,tt=bt('g58',-0.004)
print(dfx.assign(port_bp=(dfx.port*10000).round(2),tr_bp=(dfx.tr*10000).round(2))[['d','n','port_bp','tr_bp']].to_string(index=False))

print("\n=== 出场时点敏感性（09:24:58估算，门槛-0.4%）===")
for exlab in ['ex931','ex932']:
    dfx,mu,sd,tt=bt('g58',-0.004,excol=exlab)
    print("  出场%s: 日%+7.2fbp  t=%+5.2f"%(exlab,mu,tt))
