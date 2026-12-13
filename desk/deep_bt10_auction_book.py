# -*- coding: utf-8 -*-
"""关键检验：竞价盘口能不能在 09:25 之前预测最终竞价价？

如果可以，就能在 09:24:50 按预测跳空选券、赶在 09:25 撮合前把单子挂进去，
拿到真正的竞价成交价。如果不可以，这条 alpha 就只能盲报。
"""
import os
import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = os.path.join(BASE, r"tick\cb_tick_5d.parquet")
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

t = pd.read_parquet(TICK, columns=["sym", "ts", "px", "bp0", "ap0", "bv0", "av0"])
t["sym2"] = t["sym"].str.replace(".", "_", regex=False)
t["d"] = pd.to_datetime(t["ts"].dt.date)
t["hms"] = t["ts"].dt.hour * 3600 + t["ts"].dt.minute * 60 + t["ts"].dt.second
t = t[(t["bp0"] > 0) & (t["ap0"] > 0)].sort_values(["sym2", "d", "hms"])

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
mo = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "auc"})
cl = mn.groupby(["sym", "d"])["c"].last().rename("cl").reset_index()
dly = mo.merge(cl, on=["sym", "d"]).sort_values(["sym", "d"])
dly["prev"] = dly.groupby("sym")["cl"].shift(1)
dly = dly.dropna(subset=["prev"])
dly["gap_real"] = dly["auc"] / dly["prev"] - 1.0

POINTS = [("092330", 9 * 3600 + 23 * 60 + 30),
          ("092400", 9 * 3600 + 24 * 60),
          ("092430", 9 * 3600 + 24 * 60 + 30),
          ("092450", 9 * 3600 + 24 * 60 + 50),
          ("092500", 9 * 3600 + 25 * 60)]

rows = []
for (s, d), gg in t.groupby(["sym2", "d"]):
    rec = {"sym": s, "d": d}
    for tag, sec in POINTS:
        sub = gg[gg["hms"] <= sec]
        if sub.empty:
            rec["mid_" + tag] = np.nan
            rec["imb_" + tag] = np.nan
            continue
        last = sub.iloc[-1]
        rec["mid_" + tag] = (last["bp0"] + last["ap0"]) / 2.0
        rec["imb_" + tag] = (last["bv0"] - last["av0"]) / max(last["bv0"] + last["av0"], 1.0)
    rows.append(rec)
x = pd.DataFrame(rows).merge(dly[["sym", "d", "prev", "gap_real"]], on=["sym", "d"], how="inner")
print("样本 {0} 个券·日".format(len(x)))

print("\n各时点：盘口中价预测的跳空 vs 实际跳空")
print("{0:<9}{1:>8}{2:>10}{3:>10}{4:>12}{5:>10}".format("时点", "样本", "相关性", "中位误差bp", "方向命中率", "|误差|<30bp"))
for tag, _ in POINTS:
    col = "mid_" + tag
    sub = x.dropna(subset=[col])
    if len(sub) < 20:
        continue
    pred = sub[col] / sub["prev"] - 1.0
    real = sub["gap_real"]
    corr = pred.rank().corr(real.rank())
    err = (pred - real) * 1e4
    same = float((np.sign(pred) == np.sign(real)).mean()) * 100
    near = float((err.abs() < 30).mean()) * 100
    print("{0:<9}{1:>8}{2:>10.3f}{3:>10.1f}{4:>12.1f}{5:>10.1f}".format(
        tag[:2] + ":" + tag[2:4], len(sub), corr, err.median(), same, near))

# 选券能力：09:24:50 按预测跳空取最负 10 只，看实际跳空
print("\n选券：09:24:50 按盘口预测挑最跌 5 只，实际跳空与最终收益")
day_rows = []
for d, gg in x.groupby("d"):
    sub = gg.dropna(subset=["mid_092450"])
    if len(sub) < 10:
        continue
    sub = sub.copy()
    sub["pred"] = sub["mid_092450"] / sub["prev"] - 1.0
    pick = sub.sort_values("pred").head(5)
    day_rows.append((d, pick["gap_real"].mean() * 1e4, len(sub)))
if day_rows:
    dr = pd.DataFrame(day_rows, columns=["d", "avg_gap_bp", "n"])
    print("  被选中的 5 只平均实际跳空 {0:.1f}bp；全池平均跳空 {1:.1f}bp"
          .format(dr["avg_gap_bp"].mean(), x["gap_real"].mean() * 1e4))
    print("  日数 {0}".format(len(dr)))
