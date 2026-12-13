import os,sys
sys.path.insert(0,os.getcwd())
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
import pandas as pd
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD])
for lag in (1,0):
    p=dict(S.sat_params("01进攻")); p["lag"]=lag
    r=bt.run2(panel,list(S.UNIVERSE),**p)
    core=S.core_ret(panel,parts=(0.60,0.25,0.15),risk_ma=0,gold_ma=S.GOLD_GATE_MA)
    acct=blend_multi([core,r["_ret"]],[0.20,0.80],COST)
    s=stats(acct)
    print("lag=%d  年化 %.2f%%  回撤 %.2f%%  夏普 %.2f  卡玛 %.2f"%(lag,s["cagr"]*100,s["mdd"]*100,s["sharpe"],s["cagr"]/abs(s["mdd"])))
