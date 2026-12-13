import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
df=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet")
df['d']=df.ts.dt.date; df['sec']=df.ts.dt.hour*3600+df.ts.dt.minute*60+df.ts.dt.second
T=lambda h,m,s=0: h*3600+m*60+s
dh=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\cbfund\daily_hist.parquet",columns=['date','sym','pre_close'])
dh['code']=dh.sym.astype(str).str.extract(r'(\d{6})')[0]; dh['d']=pd.to_datetime(dh.date).dt.date
dh=dh.dropna(subset=['code','pre_close']).drop_duplicates(['code','d'])
rows=[]
for (s,d),g in df.groupby(['sym','d'],sort=False):
    g=g.sort_values('sec'); pos=g[g.px>0]
    if pos.empty: continue
    final=float(pos.iloc[0].px); pre=g[g.bp0>0]
    def ref(t):
        w=pre[pre.sec<=t]; return float(w.iloc[-1].bp0) if len(w) else np.nan
    ex=g[(g.sec>=T(9,31))&(g.px>0)]
    rows.append(dict(sym=s,d=d,final=final,e58=ref(T(9,24,58)),
                     ex=float(ex.iloc[0].px) if len(ex) else np.nan))
t=pd.DataFrame(rows); t['code']=t.sym.str.replace(r'^(SHSE|SZSE)\.','',regex=True)
t=t.merge(dh[['code','d','pre_close']],on=['code','d'],how='left').dropna(subset=['pre_close','ex'])
t['true_gap']=t.final/t.pre_close-1; t['g58']=t.e58/t.pre_close-1
t['filled']=t.final<=t.pre_close; t['ret']=t.ex/t.final-1-0.0001
t['sel_est']=t.g58<=-0.004; t['sel_or']=t.true_gap<=-0.004

def picks(col):
    out=[]
    for d,g in t.groupby('d'):
        c=g[(g[col])&g.filled].sort_values('g58' if col=='sel_est' else 'true_gap').head(6)
        out.append(c)
    return pd.concat(out) if out else None
pe=picks('sel_est'); po=picks('sel_or')
print("=== 逐笔分布（09:24:58，门槛-0.4%，N=6）===")
for lab,p in [('估算选券',pe),('真实跳空(上界)',po)]:
    r=p.ret*10000
    print("%-12s n=%2d  均值%+7.1f 中位%+7.1f 胜率%5.1f%% 最大%+8.1f 最小%+8.1f"
          %(lab,len(r),r.mean(),r.median(),(r>0).mean()*100,r.max(),r.min()))
    top=r.sort_values(ascending=False)
    print("             前1笔占全部收益的 %.0f%%  前2笔 %.0f%%"
          %(top.iloc[0]/r.sum()*100 if r.sum()!=0 else np.nan, top.iloc[:2].sum()/r.sum()*100 if r.sum()!=0 else np.nan))

print("\n=== 逐日留一法（估算了券，日收益bp）===")
daily=[]
for d,g in t.groupby('d'):
    c=g[g.sel_est&g.filled].sort_values('g58').head(6)
    daily.append((d,len(c),float(c.ret.sum())*0.9/6*10000 if len(c) else 0.0))
dd=pd.DataFrame(daily,columns=['d','n','bp'])
print(dd.round(2).to_string(index=False))
for i in range(len(dd)):
    rest=dd.drop(dd.index[i])
    print("  剔除 %s 后剩 %d 天: 均值 %+7.2fbp  t=%+5.2f"
          %(dd.d.iloc[i],len(rest),rest.bp.mean(),rest.bp.mean()/rest.bp.std(ddof=1)*np.sqrt(len(rest))))

print("\n=== N 敏感性（09:24:58，门槛-0.4%）===")
for N in [3,4,5,6,8,10]:
    ds=[]
    for d,g in t.groupby('d'):
        c=g[g.sel_est&g.filled].sort_values('g58').head(N)
        ds.append(float(c.ret.sum())*0.9/N*10000 if len(c) else 0.0)
    ds=pd.Series(ds)
    print("  N=%2d  日%+7.2fbp  t=%+5.2f  日均笔%4.1f"%(N,ds.mean(),ds.mean()/ds.std(ddof=1)*np.sqrt(len(ds)),
          np.mean([len(g[g.sel_est&g.filled].head(N)) for _,g in t.groupby('d')])))

print("\n=== 估算选券 与 真实跳空选券 的重合度 ===")
ke=set(zip(pe.sym,pe.d)); ko=set(zip(po.sym,po.d))
print("  估算%d笔  真实%d笔  交集%d笔  Jaccard=%.2f"%(len(ke),len(ko),len(ke&ko),len(ke&ko)/len(ke|ko)))
print("\n=== 5天的市场背景（60只券当日真实跳空<=0 的比例、中位跳空）===")
for d,g in t.groupby('d'):
    print("  %s  跌空占比%5.1f%%  中位跳空%+6.2f%%  选中且成交%d笔  该日组合%+7.1fbp"
          %(d,(g.true_gap<0).mean()*100,g.true_gap.median()*100,
            len(g[g.sel_est&g.filled]),dd[dd.d==d].bp.iloc[0]))
