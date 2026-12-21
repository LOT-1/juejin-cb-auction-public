import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd, numpy as np
import research_v79 as M
import backtest_v10 as bt, strategy_v51 as S
from backtest_v3 import load_panel
panel=load_panel(list(S.UNIVERSE)+[S.BENCH,S.RISK,S.BOND,S.GOLD])
r=bt.run2(panel,list(S.UNIVERSE),**S.sat_params("01进攻"))
ma40=panel.rolling(S.STOP_MA).mean().shift(1)
print("last date",panel.index[-1],"rows",len(panel))
