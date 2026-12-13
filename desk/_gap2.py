import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD])
r=bt.run2(panel,list(S.UNIVERSE),**S.sat_params("01进攻"))
def oc(s):
    d=pd.read_csv(os.path.join("data",s.replace(".","_")+".csv"),parse_dates=["eob"]).set_index("eob").sort_index()
    return d["open"]
O={s:oc(s) for s in list(S.UNIVERSE)+[S.RISK]}
rows=[];prev={}
for d in sorted(r["_sig"]):
    tgt=r["_sig"][d]
    for s in list(S.UNIVERSE)+[S.RISK]:
        a,b=prev.get(s,0.0),tgt.get(s,0.0)
        if abs(b-a)<1e-9: continue
        k=panel.index.searchsorted(d,side="right")
        if k>=len(panel.index): continue
        nx=panel.index[k]
        if nx not in O[s].index: continue
        k0=max(panel.index.searchsorted(d,side="right")-1,0)
        rows.append(dict(date=nx,dw=b-a,gap=O[s].loc[nx]/panel[s].iloc[k0]-1))
    prev=tgt
t=pd.DataFrame(rows); buy=t[t.dw>0].copy(); sell=t[t.dw<0].copy()
buy["y"]=pd.to_datetime(buy.date).dt.year
print("买腿 %d 笔  周末跳空 均值 %+.3f%% 中位 %+.3f%% 正比例 %.1f%% 标准差 %.3f%%"%(
 len(buy),buy.gap.mean()*100,buy.gap.median()*100,(buy.gap>0).mean()*100,buy.gap.std()*100))
print(buy.groupby("y").agg(n=("gap","size"),mean=("gap",lambda x:x.mean()*100),med=("gap",lambda x:x.median()*100)).round(3).to_string())
gb=(buy.gap*buy.dw).sum()/buy.dw.sum(); gs=(sell.gap*sell.dw.abs()).sum()/sell.dw.abs().sum()
yrs=(panel.index[-1]-pd.Timestamp("2019-01-02")).days/365.25
tot=((buy.gap*buy.dw).sum()-(sell.gap*sell.dw.abs()).sum())/yrs
print("\n按权重：买 %+.3f%% 卖 %+.3f%%  每年净差 %+.2f%%（正=尾盘执行每年可多拿）"%(gb*100,gs*100,tot*100))
