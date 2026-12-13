import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
df=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet")
df['d']=df.ts.dt.date; df['sec']=df.ts.dt.hour*3600+df.ts.dt.minute*60+df.ts.dt.second
T=lambda h,m,s=0:(h*3600+m*60+s)
EX={'09:31':T(9,31),'09:32':T(9,32),'09:33':T(9,33),'09:34':T(9,34),'09:35':T(9,35),
    '09:36':T(9,36),'09:40':T(9,40),'09:45':T(9,45),'10:00':T(10,0),
    '10:30':T(10,30),'11:30':T(11,30),'14:57':T(14,57)}
dh=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\cbfund\daily_hist.parquet",columns=['date','sym','pre_close'])
dh['code']=dh.sym.astype(str).str.extract(r'(\d{6})')[0]; dh['d']=pd.to_datetime(dh.date).dt.date
dh=dh.dropna(subset=['code','pre_close']).drop_duplicates(['code','d'])
rows=[]
for (s,d),g in df.groupby(['sym','d'],sort=False):
    g=g.sort_values('sec'); pos=g[g.px>0]
    if pos.empty: continue
    rec={'sym':s,'d':d,'final':float(pos.iloc[0].px)}
    pre=g[g.bp0>0]; w=pre[pre.sec<=T(9,24,58)]
    rec['e58']=float(w.iloc[-1].bp0) if len(w) else np.nan
    for lab,sec in EX.items():
        q=g[(g.sec>=sec)&(g.px>0)]
        rec['x_'+lab]=float(q.iloc[0].px) if len(q) else np.nan
    rows.append(rec)
t=pd.DataFrame(rows); t['code']=t.sym.str.replace(r'^(SHSE|SZSE)\.','',regex=True)
t=t.merge(dh[['code','d','pre_close']],on=['code','d'],how='left').dropna(subset=['pre_close','e58'])
t['g58']=t.e58/t.pre_close-1; t['filled']=t.final<=t.pre_close
COST=0.0001
print("出厂时点扫描（09:24:58估算，门槛-0.4%，N=6，总仓90%，成本1bp）")
print("出场     成交数  日收益bp    t值    中位日bp   累计净值   最大回撤")
for lab in EX:
    col='x_'+lab
    ds=[]; allr=[]
    for d,g in t.groupby('d'):
        c=g[g.g58<=-0.004]
        c=c[c.filled&c[col].notna()].sort_values('g58').head(6)
        r=(c[col]/c.final-1-COST) if len(c) else pd.Series(dtype=float)
        ds.append(float(r.sum())*0.9/6 if len(c) else 0.0); allr.extend(list(r))
    ds=pd.Series(ds)
    eq=(1+ds).cumprod(); dd=float((eq/eq.cummax()-1).min())
    print("%-7s  %4d   %+7.2f  %+6.2f   %+8.2f   %8.4f   %+7.2f%%"
          %(lab,len(allr),ds.mean()*10000,ds.mean()/ds.std(ddof=1)*np.sqrt(len(ds)),
            ds.median()*10000,eq.iloc[-1],dd*100))
