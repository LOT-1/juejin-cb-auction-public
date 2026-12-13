# -*- coding: utf-8 -*-
"""A 段参数网格：在「真实价差」成本下找有没有 t>2 且前后半段都为正的格子。

成本口径（实测）：
    进场 09:30 卖一溢价 11.6bp（跳空券），出场 11:24 买卖价差 5.1bp，佣金万0.5 单边。
    合计往返 ≈ 17.7bp。
评判标准（防止挑参数）：
    ① 全样本 t >= 2；② 前半段与后半段均值同号且都 > 0；③ 样本天数 >= 60。
"""
import itertools
import os

import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

ENTRY_SP = 0.00116
EXIT_SP = {"10:30": 0.00057, "11:00": 0.00053, "11:24": 0.00051, "13:00": 0.00051}
FEE = 0.00005
TIMES = {"10:30": 1030, "11:00": 1100, "11:24": 1124, "13:00": 1300}

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
mn = mn.sort_values(["sym", "d", "mi"])

op = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "open"})
cl = (mn.groupby(["sym", "d"])["c"].last().reset_index().rename(columns={"c": "close"}))
day = op.merge(cl, on=["sym", "d"]).sort_values(["sym", "d"]).copy()
day["prev"] = day.groupby("sym")["close"].shift(1)
day["prev2"] = day.groupby("sym")["close"].shift(2)
day["gap"] = day["open"] / day["prev"] - 1.0
day["prev_ret"] = day["prev"] / day["prev2"] - 1.0
day["dow"] = day["d"].dt.weekday
day = day[(day["dow"] < 5)].dropna(subset=["prev", "prev2"]).copy()

for tag, hhmm in TIMES.items():
    sub = mn[mn["hhmm"] == hhmm][["sym", "d", "c"]].rename(columns={"c": "px_" + tag})
    sub = sub.drop_duplicates(["sym", "d"])
    day = day.merge(sub, on=["sym", "d"], how="left")

print("基准样本：%d 天，%d 只" % (day["d"].nunique(), day["sym"].nunique()))


def evaluate(ghi, glo, exit_tag, topn, rfloor):
    d = day[(day["gap"] <= ghi) & (day["gap"] >= glo)
            & (day["prev_ret"] >= rfloor)
            & day["px_" + exit_tag].notna()].copy()
    if d.empty:
        return None
    cost = ENTRY_SP + EXIT_SP[exit_tag] + 2 * FEE
    rows = []
    for dt, g in d.groupby("d"):
        g = g.sort_values("gap").head(topn)
        r = g["px_" + exit_tag] / g["open"] - 1.0 - cost
        rows.append((dt, float(r.mean()), len(g)))
    eq = pd.DataFrame(rows, columns=["d", "ret", "n"]).sort_values("d")
    n = len(eq)
    if n < 40:
        return None
    mean = eq["ret"].mean()
    t = mean / eq["ret"].std() * np.sqrt(n) if eq["ret"].std() > 0 else 0.0
    h = n // 2
    m1, m2 = eq["ret"].iloc[:h].mean(), eq["ret"].iloc[h:].mean()
    cum = (1 + eq["ret"]).cumprod()
    dd = (cum / cum.cummax() - 1).min()
    return {"ghi": ghi, "glo": glo, "exit": exit_tag, "topn": topn, "rfloor": rfloor,
            "days": n, "mean_bp": mean * 1e4, "t": t, "h1": m1 * 1e4, "h2": m2 * 1e4,
            "ann": cum.iloc[-1] ** (244 / n) - 1, "dd": dd, "n": eq["n"].mean()}


res = []
for ghi, glo, et, tn, rf in itertools.product(
        [-0.004, -0.006, -0.010],
        [-0.030, -0.060, -0.100],
        ["10:30", "11:00", "11:24", "13:00"],
        [10, 20, 30],
        [-0.05, -1.0]):
    r = evaluate(ghi, glo, et, tn, rf)
    if r:
        res.append(r)

df = pd.DataFrame(res)
print("共 %d 个参数组合（扣真实价差后）" % len(df))

strong = df[(df["t"] >= 2.0) & (df["h1"] > 0) & (df["h2"] > 0) & (df["days"] >= 60)]
print("\n==== 同时满足 t>=2 且前后半段都为正的格子：%d 个 ====" % len(strong))
cols = ["ghi", "glo", "exit", "topn", "rfloor", "days", "mean_bp", "t", "h1", "h2", "ann", "dd"]
if len(strong):
    print(strong.sort_values("t", ascending=False).head(12)[cols].round(3).to_string(index=False))
else:
    print("（没有）")
    print("\n最优的 10 个（按 t 排序，看差在哪）：")
    print(df.sort_values("t", ascending=False).head(10)[cols].round(3).to_string(index=False))

print("\n==== 当前生产参数（ghi=-0.006, glo=-0.060, topn=30, rfloor=-0.05） ====")
cur = df[(df["ghi"] == -0.006) & (df["glo"] == -0.060)
         & (df["topn"] == 30) & (df["rfloor"] == -0.05)]
print(cur[["exit", "days", "mean_bp", "t", "h1", "h2", "ann", "dd"]].round(3).to_string(index=False))
