# -*- coding: utf-8 -*-
"""深度回测 第二层补：日内收益到底长什么样。

逐分钟算出「入选券从开盘到该分钟的平均收益」，和「全市场平均」对照。
目的：判断 10:30 出场是真峰，还是网格拟合出来的尖点。
"""
import os
import numpy as np
import pandas as pd

pd.set_option("display.width", 240)
BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

mn = pd.read_parquet(MINU, columns=["sym", "date", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])

op = (mn.groupby(["sym", "d"])["c"].first()).rename("op").reset_index()
# 用 mi==1 的开盘价
first = mn.sort_values(["sym", "d", "hhmm"]).groupby(["sym", "d"]).first().reset_index()
first = first[["sym", "d", "o"]].rename(columns={"o": "op"})

close = mn.groupby(["sym", "d"])["c"].last().rename("cl").reset_index()
day = first.merge(close, on=["sym", "d"])
day = day.sort_values(["sym", "d"]).reset_index(drop=True)
by = day.groupby("sym")
day["prev"] = by["cl"].shift(1)
day["prev2"] = by["cl"].shift(2)
day["gap"] = day["op"] / day["prev"] - 1.0
day["prev_ret"] = day["prev"] / day["prev2"] - 1.0
day["dow"] = day["d"].dt.weekday
day = day[(day["dow"] < 5)].dropna(subset=["prev", "prev2"]).reset_index(drop=True)

# 入选名单
sel = day[(day["gap"] <= -0.004) & (day["gap"] >= -0.060) & (day["prev_ret"] >= -0.05)].copy()
picks = []
for dt, gg in sel.groupby("d"):
    for s in gg.sort_values("gap").head(10)["sym"].tolist():
        picks.append((s, dt))
picks = pd.DataFrame(picks, columns=["sym", "d"])

mm = mn.merge(picks, on=["sym", "d"], how="inner")
mm = mm.merge(day[["sym", "d", "op"]], on=["sym", "d"], how="left")
mm["r"] = mm["c"] / mm["op"] - 1.0

curve = mm.groupby("hhmm")["r"].mean().rename("pick")
mrow = mn.merge(day[["sym", "d", "op"]], on=["sym", "d"], how="left")
mrow["r"] = mrow["c"] / mrow["op"] - 1.0
mcurve = mrow.groupby("hhmm")["r"].mean().rename("mkt")

both = pd.concat([curve, mcurve], axis=1)
both.index.name = "hhmm"
print("入选券 {0} 笔，覆盖 {1} 天".format(len(picks), picks["d"].nunique()))
print("\n时点   入选券       全市场       超额")
show = [931, 935, 940, 945, 950, 955, 1000, 1005, 1010, 1015, 1020, 1025,
        1030, 1035, 1040, 1045, 1050, 1100, 1110, 1120, 1130,
        1301, 1315, 1330, 1400, 1430, 1500]
for h in show:
    if h in both.index:
        p = both.loc[h, "pick"] * 1e4
        m = both.loc[h, "mkt"] * 1e4
        print("{0:5d}  {1:9.1f}bp  {2:9.1f}bp  {3:9.1f}bp".format(h, p, m, p - m))

sub = both.loc[[h for h in both.index if 1031 <= h <= 1130]]
print("\n10:31~11:30 入选券逐分钟收益相对 10:30 的变化（累计 bp）：")
base1030 = both.loc[1030, "pick"]
for h in [1031, 1035, 1040, 1045, 1050, 1055, 1100, 1110, 1120, 1130]:
    if h in both.index:
        print("  {0:5d}  {1:+7.1f}bp".format(h, (both.loc[h, "pick"] - base1030) * 1e4))

print("\n关键分钟的最大值与所在时点：")
cur = both["pick"].copy()
cur = cur[(cur.index <= 1130)]
print("  上午最高：{0}  时点 {1}".format("{0:.1f}bp".format(cur.max() * 1e4), cur.idxmax()))
cur2 = both["pick"]
print("  全天最高：{0}  时点 {1}".format("{0:.1f}bp".format(cur2.max() * 1e4), cur2.idxmax()))
