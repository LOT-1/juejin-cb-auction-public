import os,sys,glob
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import strategy_v51 as S
syms=list(S.UNIVERSE)+[S.RISK]
allrows=[]
for s in syms:
    p=os.path.join("data_min",s.replace(".","_")+".csv")
    if not os.path.exists(p): continue
    m=pd.read_csv(p,parse_dates=["eob"]); m["date"]=m["eob"].dt.normalize(); m["hm"]=m["eob"].dt.strftime("%H:%M")
    for d,g in m.groupby("date"):
        if len(g)<200: continue
        o=float(g["open"].iloc[0])
        def at(t):
            x=g[g["hm"]<=t]
            return float(x["close"].iloc[-1]) if len(x) else np.nan
        allrows.append(dict(sym=s,date=d,o=o,p31=at("09:31"),p35=at("09:35"),p40=at("09:40"),p1000=at("10:00"),c=float(g["close"].iloc[-1])))
t=pd.DataFrame(allrows)
for k in ("p31","p35","p40","p1000","c"):
    t["r"+k]=t[k]/t["o"]-1
print("全样本 %d 个标的-日"%len(t))
for k in ("p31","p35","p40","p1000","c"):
    col="r"+k
    print("  开盘→%-6s 均值 %+.4f%%  中位 %+.4f%%  正比例 %.1f%%"%(k,t[col].mean()*100,t[col].median()*100,(t[col]>0).mean()*100))
