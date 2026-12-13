# -*- coding: utf-8 -*-
"""出场时间曲线 + 成本敏感性：验证"10:30 出场"是真平台还是过拟合尖峰。"""
import os

import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

EXITS = [945, 1000, 1015, 1030, 1045, 1100, 1115, 1124, 1130]
FEE = 0.00005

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

for hhmm in EXITS:
    sub = (mn[mn["hhmm"] == hhmm][["sym", "d", "c"]]
           .drop_duplicates(["sym", "d"]).rename(columns={"c": "px_%d" % hhmm}))
    day = day.merge(sub, on=["sym", "d"], how="left")


def run(ghi, glo, topn, rfloor, hhmm, cost, label):
    d = day[(day["gap"] <= ghi) & (day["gap"] >= glo)
            & (day["prev_ret"] >= rfloor) & day["px_%d" % hhmm].notna()]
    rows = []
    for dt, g in d.groupby("d"):
        g = g.sort_values("gap").head(topn)
        if g.empty:
            continue
        rows.append((dt, float((g["px_%d" % hhmm] / g["open"] - 1.0 - cost).mean())))
    if len(rows) < 30:
        return None
    eq = pd.DataFrame(rows, columns=["d", "ret"]).sort_values("d")
    n = len(eq)
    mean = eq["ret"].mean()
    t = mean / eq["ret"].std() * np.sqrt(n) if eq["ret"].std() > 0 else 0.0
    h = n // 2
    return {"label": label, "exit": hhmm, "days": n, "bp": mean * 1e4, "t": t,
            "h1": eq["ret"].iloc[:h].mean() * 1e4,
            "h2": eq["ret"].iloc[h:].mean() * 1e4,
            "ann": eq["ret"].add(1).prod() ** (244 / n) - 1}


print("==== 一、出场时间曲线（生产选券：ghi=-0.6%%, glo=-6%%, top10/30） ====")
for topn in (10, 30):
    print("\n-- top%d --" % topn)
    print("%-6s %8s %8s %8s %8s %9s" % ("出场", "日均bp", "t", "前半", "后半", "年化"))
    for hhmm in EXITS:
        r = run(-0.006, -0.060, topn, -0.05, hhmm, 0.00116 + 0.00051 + 2 * FEE, "prod")
        if r:
            print("%-6d %8.1f %8.2f %8.1f %8.1f %8.0f%%" % (
                r["exit"], r["bp"], r["t"], r["h1"], r["h2"], r["ann"] * 100))

print("\n==== 二、成本敏感性（出场 10:30，top10，ghi=-0.4%%, glo=-6%%） ====")
print("%-22s %8s %8s %8s" % ("往返成本假设", "日均bp", "t", "年化"))
for extra, note in [(0.00116 + 0.00051 + 2 * FEE, "实测 11.6+5.1bp+佣金 = 17.7bp"),
                    (0.0020 + 0.0006 + 2 * FEE, "价差再放宽 20+6bp = 27bp"),
                    (0.0025 + 0.0008 + 2 * FEE, "极端 25+8bp = 34bp"),
                    (0.0030 + 0.0010 + 2 * FEE, "压力 30+10bp = 41bp")]:
    r = run(-0.004, -0.060, 10, -1.0, 1030, extra, "sens")
    if r:
        print("%-22s %8.1f %8.2f %8.0f%%" % (note, r["bp"], r["t"], r["ann"] * 100))

print("\n==== 三、逐月（出场 10:30，top10，ghi=-0.4%%） ====")
d = day[(day["gap"] <= -0.004) & (day["gap"] >= -0.060)
        & day["px_1030"].notna()]
rows = []
for dt, g in d.groupby("d"):
    g = g.sort_values("gap").head(10)
    rows.append((dt, float((g["px_1030"] / g["open"] - 1.0
                            - (0.00116 + 0.00051 + 2 * FEE)).mean())))
eq = pd.DataFrame(rows, columns=["d", "ret"]).sort_values("d").set_index("d")
m = eq["ret"].resample("M").apply(lambda s: (1 + s).prod() - 1)
print(" ".join("%s %+.1f%%" % (k.strftime("%Y-%m"), v * 100) for k, v in m.items()))
print("正收益月份 %d / %d" % ((m > 0).sum(), len(m)))
