# -*- coding: utf-8 -*-
"""日内价差的时段分布（向量化版）：进场 09:30 与出场 11:24 的成本是否对称。"""
import os

import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = os.path.join(BASE, r"tick\cb_tick_5d.parquet")
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

POINTS = [("09:30", 9, 30), ("10:30", 10, 30), ("11:24", 11, 24),
          ("13:05", 13, 5), ("14:40", 14, 40)]

tk = pd.read_parquet(TICK, columns=["sym", "ts", "px", "bp0", "ap0"])
tk["dt"] = pd.to_datetime(tk["ts"])
tk["d"] = tk["dt"].dt.date
tk["sec"] = (tk["dt"].dt.hour * 3600 + tk["dt"].dt.minute * 60
             + tk["dt"].dt.second)
tk = tk[(tk["px"] > 0) & (tk["ap0"] > 0) & (tk["bp0"] > 0)].copy()
tk["sp"] = (tk["ap0"] / tk["bp0"] - 1.0) * 1e4

frames = []
for label, hh, mm in POINTS:
    want = hh * 3600 + mm * 60
    sub = tk[(tk["sec"] >= want - 30) & (tk["sec"] <= want + 30)]
    frames.append(sub.groupby(["sym", "d"])["sp"].median().rename(label))
s = pd.concat(frames, axis=1).reset_index()
print("覆盖 (标的,日) 组合 %d 个" % len(s))

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "o", "c"])
mn["sym"] = mn["sym"].str.replace("_", ".", regex=False)
mn["d"] = pd.to_datetime(mn["date"]).dt.date
op = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "open"})
cl = (mn.sort_values(["sym", "d", "mi"]).groupby(["sym", "d"])["c"]
        .last().reset_index().rename(columns={"c": "close"}))
day = op.merge(cl, on=["sym", "d"]).sort_values(["sym", "d"]).copy()
day["prev"] = day.groupby("sym")["close"].shift(1)
day["gap"] = day["open"] / day["prev"] - 1.0
day = day.dropna(subset=["prev"])[["sym", "d", "gap"]]

s = s.merge(day, on=["sym", "d"], how="inner")
print("并入跳空后样本 %d 个" % len(s))

cols = [c for c, _, _ in POINTS]
print("\n==== 全样本：各时点买卖价差中位（bp） ====")
print(s[cols].describe(percentiles=[.5, .75]).loc[
    ["count", "mean", "50%", "75%"]].round(1).to_string())

q = s[(s["gap"] <= -0.006) & (s["gap"] >= -0.060)]
print("\n==== 跳空 -6%% 至 -0.6%%（A 段实际会买的）样本 %d ====" % len(q))
if len(q):
    print(q[cols].describe(percentiles=[.5, .75]).loc[
        ["count", "mean", "50%", "75%"]].round(1).to_string())
    print("\n进场 09:30 中位 %.1fbp + 出场 11:24 中位 %.1fbp = 单边合计 %.1fbp" % (
        q["09:30"].median(), q["11:24"].median(),
        q["09:30"].median() + q["11:24"].median()))
