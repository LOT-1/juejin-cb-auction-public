import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd
import strategy_v51 as S
from backtest_v3 import load_panel
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD]).loc["2019-01-21":]
core=S.core_ret(panel,parts=(0.60,0.25,0.15),risk_ma=0,gold_ma=S.GOLD_GATE_MA)
n=(core.index[-1]-core.index[0]).days/365.25
cagr=(1+core).prod()**(1/n)-1
print("core 年化 %.2f%%  波动 %.2f%%  n=%d  区间 %s~%s"%(cagr*100,core.std()*244**0.5*100,len(core),core.index[0].date(),core.index[-1].date()))
