import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
START=pd.Timestamp("2019-01-21"); SPLIT=pd.Timestamp("2023-01-01")
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD]).loc[START:]
base=dict(S.sat_params("01进攻"))
def cg(x):
    if len(x)<100: return np.nan
    n=(x.index[-1]-x.index[0]).days/365.25
    return (1+x).prod()**(1/n)-1
print("%-22s %7s %7s %6s | %7s %7s %6s"%("核心/波动","全期","回撤","卡玛","19-22","23-26","两段卡玛低"))
for cw in (0.20,0.30,0.40,0.50):
    for tv in (0.22,0.26,0.30):
        p=dict(base); p["target_vol"]=tv
        r=bt.run2(panel,list(S.UNIVERSE),**p)
        core=S.core_ret(panel,parts=(0.60,0.25,0.15),risk_ma=0,gold_ma=S.GOLD_GATE_MA)
        acct=blend_multi([core,r["_ret"]],[cw,1-cw],COST)
        s=stats(acct)
        a=blend_multi([core,r["_ret"].loc[:SPLIT]],[cw,1-cw],COST)
        b=blend_multi([core,r["_ret"].loc[SPLIT:]],[cw,1-cw],COST)
        sa=stats(a); sb=stats(b)
        lo=min(sa["cagr"]/abs(sa["mdd"]),sb["cagr"]/abs(sb["mdd"]))
        print("%-22s %6.2f%% %6.2f%% %6.2f | %6.2f%% %6.2f%% %6.2f"%(
            "cw=%.2f tv=%.2f"%(cw,tv),s["cagr"]*100,s["mdd"]*100,s["cagr"]/abs(s["mdd"]),
            sa["cagr"]*100,sb["cagr"]*100,lo))
