# -*- coding: utf-8 -*-
"""持仓只数扫描（出场 10:30、ghi=-0.4%、真实价差 17.7bp）。"""
import os

import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")
COST = 0.00116 + 0.00051 + 2 * 0.00005

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
mn = mn.sort_values(["sym", "d", "mi"])
op = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "open"})
cl = mn.groupby(["sym", "d"])["c"].last().reset_index().rename(columns={"c": "close"})
day = op.merge(cl, on=["sym", "d"]).sort_values(["sym", "d"]).copy()
day["prev"] = day.groupby("sym")["close"].shift(1)
day["prev2"] = day.groupby("sym")["close"].shift(2)
day["gap"] = day["open"] / day["prev"] - 1.0
day["prev_ret"] = day["prev"] / day["prev2"] - 1.0
day["dow"] = day["d"].dt.weekday
day = day[day["dow"] < 5].dropna(subset=["prev", "prev2"]).copy()
px = (mn[mn["hhmm"] == 1030][["sym", "d", "c"]]
      .drop_duplicates(["sym", "d"]).rename(columns={"c": "px"}))
day = day.merge(px, on=["sym", "d"], how="left")

sel = day[(day["gap"] <= -0.004) & (day["gap"] >= -0.060) & day["px"].notna()]

print("%-6s %8s %6s %8s %8s %8s %9s %8s" % (
    "只数", "日均bp", "t", "前半", "后半", "日均笔数", "年化", "回撤"))
for topn in (5, 10, 15, 20, 30):
    rows = []
    for dt, g in sel.groupby("d"):
        g = g.sort_values("gap").head(topn)
        if g.empty:
            continue
        rows.append((dt, float((g["px"] / g["open"] - 1.0 - COST).mean()), len(g)))
    eq = pd.DataFrame(rows, columns=["d", "ret", "n"]).sort_values("d")
    n = len(eq)
    mean = eq["ret"].mean()
    t = mean / eq["ret"].std() * (n ** 0.5)
    h = n // 2
    cum = (1 + eq["ret"]).cumprod()
    dd = (cum / cum.cummax() - 1).min()
    print("%-6d %8.1f %6.2f %8.1f %8.1f %8.1f %8.0f%% %8.1f%%" % (
        topn, mean * 1e4, t,
        eq["ret"].iloc[:h].mean() * 1e4, eq["ret"].iloc[h:].mean() * 1e4,
        eq["n"].mean(), (cum.iloc[-1] ** (244 / n) - 1) * 100, dd * 100))
