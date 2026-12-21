import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
BAD=("债","货币","黄金","白银","豆粕","原油","能源化工","有色期货")
START=pd.Timestamp("2019-01-21")
d=pd.read_csv("etf_universe.csv"); d=d[~d["sec_name"].str.contains("联接|LOF|分级",na=False)]
nm=dict(zip(d.symbol,d.sec_name))
syms=[s for s in d.symbol if os.path.exists(os.path.join("data",s.replace(".","_")+".csv"))]
panel=load_panel(list(dict.fromkeys(syms+list(S.UNIVERSE)+[S.BENCH,S.RISK]))).loc[START:]
amt={}
for s in syms:
    df=pd.read_csv(os.path.join("data",s.replace(".","_")+".csv")).rename(columns={"date":"eob"}).set_index("eob").sort_index()
    amt[s]=float((pd.to_numeric(df.volume,errors="coerce")*pd.to_numeric(df.close,errors="coerce")).tail(250).mean())
a=pd.Series(amt).sort_values(ascending=False)
eq=[s for s in a.index if not any(k in str(nm.get(s,"")) for k in BAD) and s in panel.columns]
base=dict(S.sat_params("01进攻"))
core=S.core_ret(panel,parts=(0.60,0.25,0.15),risk_ma=0,gold_ma=S.GOLD_GATE_MA)
def run(u,tag):
    r=bt.run2(panel,u,**base)
    s=stats(blend_multi([core,r["_ret"]],[0.20,0.80],COST))
    print("%-28s n=%2d  年化 %6.2f%%  回撤 %6.2f%%  卡玛 %.2f"%(tag,len(u),s["cagr"]*100,s["mdd"]*100,s["cagr"]/abs(s["mdd"])))
for k in (10,15,20,30,50):
    run(eq[:k], "流动性前 %d 只 + 动量"%k)
run(list(S.UNIVERSE),"现役 11 只（手工）")
