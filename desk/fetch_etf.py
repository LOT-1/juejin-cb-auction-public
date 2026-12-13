# -*- coding: utf-8 -*-
"""把 2018-06 之前上市的真 ETF 全部拉一遍日线，用于"不做手工挑池"的合理性检验。"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import pandas as pd
import market_data as md

d = pd.read_csv(os.path.join(BASE, "etf_universe.csv"))
d = d[~d["sec_name"].str.contains("联接|LOF|分级", na=False)]
syms = list(d["symbol"])
print("待取 %d 只" % len(syms))

ok, bad = 0, []
for i, s in enumerate(syms, 1):
    try:
        df = md.fetch_daily(s, start="2018-01-01")
    except Exception as exc:
        df = None
        print("EXC", s, exc)
    if df is None or len(df) < 200:
        bad.append(s)
    else:
        ok += 1
    if i % 20 == 0:
        print("  %d/%d  ok=%d" % (i, len(syms), ok), flush=True)

print("成功 %d，失败 %d" % (ok, len(bad)))
with open(os.path.join(BASE, "etf_bad.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(bad))
