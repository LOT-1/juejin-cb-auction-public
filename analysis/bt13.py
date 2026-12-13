import pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')
df=pd.read_parquet(r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\tick\cb_tick_5d.parquet")
df['d']=df.ts.dt.date
df['sec']=df.ts.dt.hour*3600+df.ts.dt.minute*60+df.ts.dt.second
def last_before(sub,t):
    w=sub[(sub.sec<=t)&(sub.bp0>0)]
    return (float(w.iloc[-1].bp0),float(w.iloc[-1].sec)) if len(w) else (np.nan,np.nan)
rows=[]
for (s,d),sub in df.groupby(['sym','d'],sort=False):
    sub=sub.sort_values('sec')
    pos=sub[sub.px>0]
    if pos.empty or (sub.bp0>0).sum()<2: continue
    final=float(pos.iloc[0].px)
    p1,s1=last_before(sub,9*3600+24*60+41)
    p2,s2=last_before(sub,9*3600+24*60+47)
    p3,s3=last_before(sub,9*3600+24*60+53)
    p4,s4=last_before(sub,9*3600+24*60+58)
    if any(np.isnan([p3,p4])): continue
    tf=9*3600+25*60
    slope=(p3-p1)/(s3-s1) if (not np.isnan(p1)) and s3>s1 else 0.0
    ext_full=p3+slope*(tf-s3)
    ext_half=p3+0.5*slope*(tf-s3)
    rows.append(dict(sym=s,d=d,final=final,r2453=p3,r2458=p4,ext_full=ext_full,ext_half=ext_half,
                     slope_bp=slope/p3*10000 if p3 else 0))
r=pd.DataFrame(rows)
print("样本:",len(r))
def stat(name,col):
    e=((r[col]/r.final-1)*10000)
    return "%-12s 均值%+7.2f 中位%+7.2f |误差|均值%7.2f |误差|中位%7.2f σ%7.2f <5bp占比%5.1f%%"%(
        name,e.mean(),e.median(),e.abs().mean(),e.abs().median(),e.std(),(e.abs()<5).mean()*100)
print("\n=== 全样本：各口径对最终竞价价的误差 ===")
for n,c in [('09:24:53原始','r2453'),('09:24:58原始','r2458'),('斜率外推(全)','ext_full'),('斜率外推(半)','ext_half')]:
    print(stat(n,c))
print("\n斜率分布: 中位 %+.2fbp/秒  均值 %+.2fbp/秒  >0占比 %.1f%%"
      %(r.slope_bp.median(),r.slope_bp.mean(),(r.slope_bp>0).mean()*100))
sel=r[(r.r2453/r.final-1)*10000 < -20]
print("\n=== 只看“估算明显偏低”的券（r2453 低于最终价 20bp 以上，n=%d）==="%len(sel))
def stat2(name,col):
    e=((sel[col]/sel.final-1)*10000)
    return "%-12s 均值%+7.2f 中位%+7.2f |误差|均值%7.2f"%(name,e.mean(),e.median(),e.abs().mean())
for n,c in [('09:24:53原始','r2453'),('09:24:58原始','r2458'),('斜率外推(全)','ext_full'),('斜率外推(半)','ext_half')]:
    print(stat2(n,c))
r.to_csv(r"C:\Users\user\掘金\research\auction_extrap.csv",index=False,encoding='utf-8-sig')
