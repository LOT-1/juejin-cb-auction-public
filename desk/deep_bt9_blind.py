# -*- coding: utf-8 -*-
"""盲报约束下的真实收益：09:25 前拿不到竞价价，只能按盘前信息选券。

规则：
  09:23:30 按代理分数选 K 只，限价 = 昨收 x (1+LIM)，盲报
  09:25 竞价撮合，只有 gap <= LIM 的才成交
  09:31 卖出
这样才是「能执行」的版本，和「事后按竞价价挑最跌的 10 只」不是一回事。
"""
import os
import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
mo = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "op"})
cl = mn.groupby(["sym", "d"])["c"].last().rename("cl").reset_index()
hi = mn.groupby(["sym", "d"])["c"].max().rename("dhi").reset_index()
lo = mn.groupby(["sym", "d"])["c"].min().rename("dlo").reset_index()
day = mo.merge(cl, on=["sym", "d"]).merge(hi, on=["sym", "d"]).merge(lo, on=["sym", "d"])
day = day.sort_values(["sym", "d"]).reset_index(drop=True)
by = day.groupby("sym")
day["prev"] = by["cl"].shift(1)
day["prev2"] = by["cl"].shift(2)
day["prev5"] = by["cl"].shift(5)
day["gap"] = day["op"] / day["prev"] - 1.0
day["prev_ret"] = day["prev"] / day["prev2"] - 1.0
day["ret5"] = day["prev"] / day["prev5"] - 1.0
day["dhi_p"] = by["dhi"].shift(1)
day["dlo_p"] = by["dlo"].shift(1)
day["rng"] = (day["dhi_p"] - day["dlo_p"]) / day["prev"]
day["dow"] = day["d"].dt.weekday
day = day[(day["dow"] < 5)].dropna(subset=["prev", "prev2", "prev5"]).reset_index(drop=True)
s = mn.loc[mn["hhmm"] == 931, ["sym", "d", "c"]].drop_duplicates(["sym", "d"])
day = day.merge(s.rename(columns={"c": "px931"}), on=["sym", "d"], how="left")
day = day.dropna(subset=["px931"])

# 只保留可交易池：价格 90-250、昨日振幅 <=20%（对齐生产口径，用已知信息）
u = day[(day["op"] >= 90) & (day["op"] <= 250) & (day["rng"] <= 0.20)].copy()
print("池子 {0} 个券·日，{1} 天".format(len(u), u["d"].nunique()))

# 代理与 gap 的关系
print("\n代理特征与当日 gap 的相关（日截面 Spearman 的均值）：")
for f in ["prev_ret", "ret5", "rng", "prev"]:
    ics = []
    for dt, gg in u.groupby("d"):
        gg = gg.dropna(subset=[f, "gap"])
        if len(gg) < 20:
            continue
        ics.append(gg[f].rank().corr(gg["gap"].rank()))
    ics = np.array([x for x in ics if not np.isnan(x)])
    print("  {0:<9} IC={1:+.4f}  t={2:+.2f}".format(f, ics.mean(), ics.mean() / ics.std() * np.sqrt(len(ics))))

COST = 0.00090 + 2 * 0.00005


def blind(k=10, lim=-0.006, score=None, asc=True, deploy=0.90):
    """盲报：按 score 选 k 只，限价昨收x(1+lim)，只有 gap<=lim 的成交。"""
    rows = []
    for dt, gg in u.groupby("d"):
        if score is None:
            pick = gg.sample(n=min(k, len(gg)), random_state=int(dt.toordinal()) % 99991)
        else:
            pick = gg.sort_values(score, ascending=asc).head(k)
        fill = pick[pick["gap"] <= lim]
        r = fill["px931"] / fill["op"] - 1.0 - COST
        w = deploy / float(k)
        rows.append((dt, float((r * w).sum()), len(fill), float(r.mean()) if len(fill) else np.nan))
    eq = pd.DataFrame(rows, columns=["d", "ret", "n", "tr"]).sort_values("d")
    n = len(eq)
    mu, sd = eq["ret"].mean(), eq["ret"].std()
    t = mu / sd * np.sqrt(n)
    cum = (1 + eq["ret"]).cumprod()
    ann = cum.iloc[-1] ** (244.0 / n) - 1
    dd = float((cum / cum.cummax() - 1).min())
    return {"mu": mu * 1e4, "t": t, "ann": ann * 100, "dd": dd * 100,
            "fills": eq["n"].mean(), "tr": eq["tr"].mean() * 1e4,
            "eq": eq, "days": n}


print("\n" + "=" * 90)
print("盲报版本：不同选券代理（K=10，限价 -0.6%，09:31 卖，90% 仓）")
print("=" * 90)
print("{0:<22}{1:>10}{2:>8}{3:>11}{4:>10}{5:>10}{6:>10}".format(
    "选券方式", "日均bp", "t", "年化%", "回撤%", "日均成交", "单笔bp"))
cases = [
    ("随机", None, True),
    ("昨日跌幅最深", "prev_ret", True),
    ("5日动量最弱", "ret5", True),
    ("5日动量最强", "ret5", False),
    ("昨日振幅最大", "rng", False),
    ("价格最低", "prev", True),
]
for lab, sc, asc in cases:
    r = blind(score=sc, asc=asc)
    print("{0:<22}{1:>10.2f}{2:>8.2f}{3:>11.1f}{4:>10.1f}{5:>10.1f}{6:>10.1f}".format(
        lab, r["mu"], r["t"], r["ann"], r["dd"], r["fills"], r["tr"]))

print("\n" + "=" * 90)
print("限价门槛扫描（随机选券 K=10）")
print("=" * 90)
for lim in [-0.004, -0.006, -0.010, -0.015, -0.020]:
    r = blind(lim=lim)
    print("限价 {0:5.1f}% -> 日均 {1:6.2f}bp  t={2:5.2f}  年化 {3:7.1f}%  日均成交 {4:4.1f} 只  单笔 {5:6.1f}bp"
          .format(lim * 100, r["mu"], r["t"], r["ann"], r["fills"], r["tr"]))

print("\n" + "=" * 90)
print("对比：事后按最终竞价价挑最跌的 10 只（不可执行，仅作上界）")
print("=" * 90)
rows = []
for dt, gg in u.groupby("d"):
    pick = gg[gg["gap"] <= -0.004].sort_values("gap").head(10)
    r = pick["px931"] / pick["op"] - 1.0 - COST
    rows.append((dt, float((r * (0.90 / 10.0)).sum())))
eq = pd.DataFrame(rows, columns=["d", "ret"]).sort_values("d")
n = len(eq)
mu, sd = eq["ret"].mean(), eq["ret"].std()
cum = (1 + eq["ret"]).cumprod()
print("日均 {0:.2f}bp  t={1:.2f}  年化 {2:.1f}%".format(
    mu * 1e4, mu / sd * np.sqrt(n), (cum.iloc[-1] ** (244.0 / n) - 1) * 100))
