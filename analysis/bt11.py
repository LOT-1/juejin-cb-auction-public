import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
p=r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet"
df=pd.read_parquet(p)
df['d']=df.ts.dt.date
df['hh']=df.ts.dt.hour; df['mm']=df.ts.dt.minute; df['ss']=df.ts.dt.second

rows=[]
neg=0
for (s,d),sub in df.groupby(['sym','d'],sort=False):
    pos=sub[sub.px>0].sort_values('ts')
    if pos.empty: continue
    final=float(pos.iloc[0].px); tfin=pos.iloc[0].ts
    pre=sub[(sub.bp0>0)]
    if pre.empty: continue
    rec={'sym':s,'d':d,'final':final}
    for h,m,sec,lab in [(9,24,50,'r2450'),(9,24,53,'r2453'),(9,24,56,'r2456'),(9,24,58,'r2458')]:
        w=pre[(pre.hh==h)&(pre.mm==m)&(pre.ss<=sec)]
        rec[lab]=float(w.iloc[-1].bp0) if len(w) else np.nan
        rec[lab+'_eq']=bool(len(w) and abs(float(w.iloc[-1].bp0)-float(w.iloc[-1].ap0))<1e-9)
    rows.append(rec)
r=pd.DataFrame(rows)
print("样本 bond-day 数:",len(r),"  涉及日:",sorted(r.d.unique()))
print("bp0==ap0 占比(09:24:50):",round(r.r2450_eq.mean()*100,1),"%")

print("\n=== 各时点虚拟撮合价 对 最终竞价价 的误差(bp) ===")
print("时点      有效数   均值    中位    |误差|均值  |误差|中位   标准差   误差<5bp占比")
for lab in ['r2450','r2453','r2456','r2458']:
    v=r.dropna(subset=[lab])
    e=(v[lab]/v.final-1)*10000
    print("%-8s %5d  %+7.2f %+7.2f   %8.2f   %8.2f   %7.2f   %6.1f%%"
          %(lab,len(e),e.mean(),e.median(),e.abs().mean(),e.abs().median(),e.std(),(e.abs()<5).mean()*100))

print("\n=== 09:24:50 到 09:25:00 的价格位移(bp) ===")
v=r.dropna(subset=['r2450'])
mv=(v.final/v.r2450-1)*10000
print("均值 %+.2f  中位 %+.2f  标准差 %.2f  |位移|>20bp 占比 %.1f%%  同向占比 %.1f%%"
      %(mv.mean(),mv.median(),mv.std(),(mv.abs()>20).mean()*100,(mv>0).mean()*100))
print("分位: 5%%=%+.1f 25%%=%+.1f 50%%=%+.1f 75%%=%+.1f 95%%=%+.1f"
      %tuple(np.percentile(mv,[5,25,50,75,95])))

print("\n=== 若把下单时点从 09:24:52 推迟到 09:24:58，误差下降多少 ===")
a=r.dropna(subset=['r2450','r2458'])
e0=((a.r2450/a.final-1)*10000).abs(); e1=((a.r2458/a.final-1)*10000).abs()
print("09:24:50 |误差|均值 %.2fbp  ->  09:24:58 %.2fbp   下降 %.1f%%  (n=%d)"%(e0.mean(),e1.mean(),(1-e1.mean()/e0.mean())*100,len(a)))
print("逐券相关性: corr(|e2450|,|e2458|) = %.3f"%(np.corrcoef(e0,e1)[0,1]))
r.to_csv(r"C:\Users\user\掘金\research\auction_ref_probe.csv",index=False,encoding='utf-8-sig')
print("\n明细已存 research\auction_ref_probe.csv")
