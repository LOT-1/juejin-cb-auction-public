import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD])
def go(pn,lag,tag):
    p=dict(S.sat_params("01进攻")); p["lag"]=lag
    r=bt.run2(pn,list(S.UNIVERSE),**p)
    core=S.core_ret(pn,parts=(0.60,0.25,0.15),risk_ma=0,gold_ma=S.GOLD_GATE_MA)
    acct=blend_multi([core,r["_ret"]],[0.20,0.80],COST)
    s=stats(acct)
    print("%-34s 年化 %.2f%%  回撤 %.2f%%  夏普 %.2f  卡玛 %.2f"%(tag,s["cagr"]*100,s["mdd"]*100,s["sharpe"],s["cagr"]/abs(s["mdd"])))
go(panel,1,"基线：周五信号 周一开盘（引擎=周五收盘）")
p2=panel.copy(); p2.index=p2.index+pd.Timedelta(days=1)
go(p2,2,"周四信号 周五收盘买（迟一天真信号）")
go(p2,1,"周四信号 周四收盘买（对照）")
