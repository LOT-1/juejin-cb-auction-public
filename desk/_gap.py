import os,sys,json
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD])
r=bt.run2(panel,list(S.UNIVERSE),**S.sat_params("01进攻"))
DATA="data"
def oc(s):
    d=pd.read_csv(os.path.join(DATA,s.replace(".","_")+".csv"),parse_dates=["eob"]).set_index("eob").sort_index()
    return d["open"],d["close"]
O={};C={}
for s in list(S.UNIVERSE)+[S.RISK]:
    O[s],C[s]=oc(s)
rows=[];prev={}
for d in sorted(r["_sig"]):
    tgt=r["_sig"][d]
    for s in list(S.UNIVERSE)+[S.RISK]:
        a,b=prev.get(s,0.0),tgt.get(s,0.0)
        if abs(b-a)<1e-9 or s not in O: continue
        k=panel.index.searchsorted(d,side="right")
        if k>=len(panel.index): continue
        nx=panel.index[k]
        if nx not in O[s].index: continue
        k0=max(panel.index.searchsorted(d,side="right")-1,0)
        pc=panel[s].iloc[k0]
        rows.append(dict(dw=b-a, gap=O[s].loc[nx]/pc-1, intra=C[s].loc[nx]/O[s].loc[nx]-1))
    prev=tgt
t=pd.DataFrame(rows)
buy=t[t["dw"]>0]; sell=t[t["dw"]<0]
gb=(buy["gap"]*buy["dw"]).sum()/buy["dw"].sum()
gs=(sell["gap"]*sell["dw"].abs()).sum()/sell["dw"].abs().sum()
print("买入腿 加权周末跳空 %+.3f%%  卖出腿 %+.3f%%  净差 %+.3f%%（每次换仓、按权重）"%(gb*100,gs*100,(gb-gs)*100))
print("买腿笔数 %d 卖腿 %d"%(len(buy),len(sell)))
# 每年换手次数推算
yrs=(panel.index[-1]-pd.Timestamp("2019-01-02")).days/365.25
print("年均买腿笔数 %.1f  →  每年让掉的毛利 ≈ %.2f%%"%(len(buy)/yrs,(gb-gs)*len(buy)/yrs*100))

