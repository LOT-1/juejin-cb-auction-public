# -*- coding: utf-8 -*-
"""成交概率实测：09:30:05 以「现价×(1+b)」挂限价买单，180 秒内能否成交。

之前所有回测都假设按开盘价成交。实盘是限价单，一旦卖一在限价之外就挂着不动，
3 分钟后被撤——02 至今 0 成交很可能就死在这一步。这里用真实五档快照量化。
"""
import os

import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = os.path.join(BASE, r"tick\cb_tick_5d.parquet")
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

BUFFERS = [0.005, 0.010, 0.015, 0.020, 0.030]
WAIT = 180          # 秒，到 09:33:00 撤单
OPEN_S = 9 * 3600 + 30 * 60

tk = pd.read_parquet(TICK)
tk["dt"] = pd.to_datetime(tk["ts"])
tk["d"] = tk["dt"].dt.date
tk["sec"] = (tk["dt"].dt.hour * 3600 + tk["dt"].dt.minute * 60
             + tk["dt"].dt.second)
tk = tk[(tk["px"] > 0) & (tk["ap0"] > 0) & (tk["sec"] >= OPEN_S)].copy()
print("09:30 之后有效快照:", len(tk), " 标的:", tk["sym"].nunique(),
      " 交易日:", tk["d"].nunique())

# 昨日收盘价（用于算跳空）
mn = pd.read_parquet(MINU, columns=["sym", "date", "hhmm", "c"])
mn["sym2"] = mn["sym"].str.replace("_", ".", regex=False)
mn["d"] = pd.to_datetime(mn["date"]).dt.date
close = (mn.sort_values(["sym2", "d", "hhmm"])
           .groupby(["sym2", "d"])["c"].last().reset_index())

HIST = {}
for sym, grp in close.groupby("sym2"):
    grp = grp.sort_values("d")
    HIST[sym] = (list(grp["d"]), list(grp["c"]))


def prev_close(sym, d):
    ds, cs = HIST.get(sym, ([], []))
    best = None
    for i, x in enumerate(ds):
        if x < d:
            best = cs[i]
        else:
            break
    return best

rows = []
for (sym, d), g in tk.groupby(["sym", "d"]):
    g = g.sort_values("sec")
    if g.empty:
        continue
    t0 = int(g["sec"].iloc[0])
    px0 = float(g["px"].iloc[0])
    ap0 = float(g["ap0"].iloc[0])
    # 09:30 那一刻的价差（卖一相对现价）
    spread = ap0 / px0 - 1.0
    win = g[g["sec"] <= t0 + WAIT]
    rec = {"sym": sym, "d": d, "px0": px0, "spread": spread,
           "min_ap": float(win["ap0"].min()) if len(win) else np.nan}
    for b in BUFFERS:
        lim = px0 * (1.0 + b)
        hit = win[win["ap0"] <= lim]
        if len(hit):
            f = hit.iloc[0]
            rec["f_%.3f" % b] = 1
            rec["px_%.3f" % b] = float(f["ap0"])
            rec["lag_%.3f" % b] = int(f["sec"]) - t0
        else:
            rec["f_%.3f" % b] = 0
            rec["px_%.3f" % b] = np.nan
            rec["lag_%.3f" % b] = np.nan
    rows.append(rec)

df = pd.DataFrame(rows)

# 跳空（对昨日收盘）
df["prev"] = [prev_close(a, b) for a, b in zip(df["sym"], df["d"])]
df["prev"] = df["prev"].astype(float)
df["gap"] = df["px0"] / df["prev"] - 1.0

print("\n==== 开盘卖一相对现价的溢价（bp） ====")
print((df["spread"] * 1e4).describe(
    percentiles=[.1, .25, .5, .75, .9]).round(1).to_string())

sel = df[(df["gap"] <= -0.006) & (df["gap"] >= -0.060)]
print("\n==== A 段选券口径（跳空 -6% 至 -0.6%）样本 {} 个 ====".format(len(sel)))
print("跳空中位 %.2f%%，卖一溢价中位 %.1fbp" % (
    sel["gap"].median() * 100, sel["spread"].median() * 1e4))

print("\n==== 180 秒内成交概率 ====")
print("%-10s %8s %8s %10s %10s" % ("限价上浮", "全样本", "A段样本", "A段中位延迟", "A段成交价溢价"))
for b in BUFFERS:
    fa = df["f_%.3f" % b].mean()
    fs = sel["f_%.3f" % b].mean() if len(sel) else np.nan
    lag = sel["lag_%.3f" % b].median() if len(sel) else np.nan
    slip = ((sel["px_%.3f" % b] / sel["px0"] - 1.0).median() * 1e4
            if len(sel) else np.nan)
    print("%-10s %7.1f%% %7.1f%% %9.0f秒 %9.1fbp" % (
        "%.1f%%" % (b * 100), fa * 100, fs * 100, lag, slip))

print("\n==== 若一档不成交，卖一最远到哪（A段样本） ====")
far = (sel["min_ap"] / sel["px0"] - 1.0) * 1e4
print(far.describe(percentiles=[.5, .75, .9, .95]).round(1).to_string())

out = os.path.join(BASE, r"hf\fill_prob.csv")
df.to_csv(out, index=False, encoding="utf-8-sig")
print("\n明细已存:", out)
