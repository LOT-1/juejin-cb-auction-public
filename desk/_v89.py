import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
BAD=("债","货币","黄金","白银","豆粕","原油","能源化工","有色期货")
BROAD=("沪深300","上证50","中证500","中证1000","上证180","中证800","深证100","中证100","全指","综指","A50","创业板","科创50","上证综指","中证A","180","380","MSCI","标普")
START=pd.Timestamp("2019-01-21")
d=pd.read_csv("etf_universe.csv"); d=d[~d["sec_name"].str.contains("联接|LOF|分级",na=False)]
nm=dict(zip(d.symbol,d.sec_name))
syms=[s for s in d.symbol if os.path.exists(os.path.join("data",s.replace(".","_")+".csv"))]
panel=load_panel(list(dict.fromkeys(syms+list(S.UNIVERSE)+[S.BENCH,S.RISK]))).loc[START:]
amt={}
for s in syms:
    df=pd.read_csv(os.path.join("data",s.replace(".","_")+".csv")).rename(columns={"date":"eob"}).set_index("eob").sort_index()
    amt[s]=float((pd.to_numeric(df.volume,errors="coerce")*pd.to_numeric(df.close,errors="coerce")).tail(250).mean())
a=pd.Series(amt)
base=dict(S.sat_params("01进攻"))
core=S.core_ret(panel,parts=(0.60,0.25,0.15),risk_ma=0,gold_ma=S.GOLD_GATE_MA)
def run(u,tag):
    r=bt.run2(panel,u,**base)
    s=stats(blend_multi([core,r["_ret"]],[0.20,0.80],COST))
    print("%-30s n=%2d  年化 %6.2f%%  回撤 %6.2f%%  卡玛 %.2f"%(tag,len(u),s["cagr"]*100,s["mdd"]*100,s["cagr"]/abs(s["mdd"])))
    return r
for th in (1e7,2e7,5e7):
    sec=[s for s in syms if a.get(s,0)>=th and not any(k in str(nm.get(s,"")) for k in BAD+BROAD)
         and s in panel.columns and panel[s].notna().sum()>400]
    run(sec,"窄基·日均≥%.0f00万"%(th/1e7))
r=run(list(S.UNIVERSE),"现役 11 只")
y=r["_ret"].groupby(r["_ret"].index.year).apply(lambda x:(1+x).prod()-1)
print("\n现役逐年(卫星):"," ".join("%d:%+.0f%%"%(i,y[i]*100) for i in sorted(y.index)))
keep=[i for i in sorted(y.index) if i not in (2020,2025)]
p=1.0
for i in keep: p*=1+y[i]
yrs=(panel.index[-1]-panel.index[0]).days/365.25
print("拿掉 2020 与 2025 后：卫星合计 %+.1f%%，折算年化 %.2f%%（其余 %.1f 年）"%((p-1)*100,(p**(1/(yrs-2))-1)*100,yrs-2))
