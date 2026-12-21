import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
from backtest_v26 import blend_multi
from backtest_v2 import COST
from backtest_v37 import stats
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD])
r=bt.run2(panel,list(S.UNIVERSE),**S.sat_params("01进攻"))
core=S.core_ret(panel,parts=(0.60,0.25,0.15),risk_ma=0,gold_ma=S.GOLD_GATE_MA)
sat=r["_ret"]
print("sat  first/last",sat.index[0].date(),sat.index[-1].date(),"n",len(sat),"cagr %.2f%%"%(r["cagr"]*100))
print("core first/last",core.index[0].date(),core.index[-1].date(),"n",len(core),"cagr %.2f%%"%((1+core).prod()**(365.25/(core.index[-1]-core.index[0]).days)-1)*100)
print("sat nan",int(sat.isna().sum()),"core nan",int(core.isna().sum()))
print("sat mean %.4f%% sd %.3f%%"%(sat.mean()*100,sat.std()*100))
print("core mean %.4f%% sd %.3f%%"%(core.mean()*100,core.std()*100))
acct=blend_multi([core,sat],[0.20,0.80],COST)
print("blend cagr %.2f%%  n=%d"%(stats(acct)["cagr"]*100,len(acct)))
naive=0.2*core.reindex(acct.index).fillna(0)+0.8*sat.reindex(acct.index).fillna(0)
print("手算 0.2/0.8 复利 %.2f%%"%(((1+naive).prod()**(365.25/(naive.index[-1]-naive.index[0]).days)-1)*100))
