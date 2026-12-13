import os,sys
sys.path.insert(0,os.getcwd())
import pandas as pd
from gm.api import *
set_token("REDACTED_EMGM_TOKEN")
df=get_symbols(sec_type1=1020, exchanges=["SHSE","SZSE"], df=True)
df["listed"]=pd.to_datetime(df["listed_date"]).dt.tz_localize(None)
etf=df[df["sec_name"].str.contains("ETF",na=False)].copy()
print("含 ETF 字样 %d 只"%len(etf))
old=etf[etf["listed"]<="2018-06-01"]
print("2018-06-01 前上市 %d 只"%len(old))
print(old.groupby(old["listed"].dt.year).size().to_string())
old[["symbol","sec_name","listed"]].to_csv("etf_universe.csv",index=False,encoding="utf-8")
print(old[["symbol","sec_name","listed"]].head(8).to_string())
