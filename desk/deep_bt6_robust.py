# -*- coding: utf-8 -*-
"""深度回测 稳健层：t=7.77 可信吗？

三个必须回答的问题：
1. 每日收益分布长什么样，为什么波动这么小
2. 选券用「最终竞价价」排序是前视，真实只能在 09:20 看指示价。
   给 gap 加噪声模拟指示价误差，看选券退化到什么程度。
3. 完全不选券、在跳空池里随机抽 10 只，还剩多少。
"""
import os
import numpy as np
import pandas as pd

pd.set_option("display.width", 240)
BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
mo = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "op"})
cl = mn.groupby(["sym", "d"])["c"].last().rename("cl").reset_index()
day = mo.merge(cl, on=["sym", "d"]).sort_values(["sym", "d"]).reset_index(drop=True)
by = day.groupby("sym")
day["prev"] = by["cl"].shift(1)
day["prev2"] = by["cl"].shift(2)
day["gap"] = day["op"] / day["prev"] - 1.0
day["prev_ret"] = day["prev"] / day["prev2"] - 1.0
day["dow"] = day["d"].dt.weekday
day = day[(day["dow"] < 5)].dropna(subset=["prev", "prev2"]).reset_index(drop=True)
s = mn.loc[mn["hhmm"] == 931, ["sym", "d", "c"]].drop_duplicates(["sym", "d"])
day = day.merge(s.rename(columns={"c": "px931"}), on=["sym", "d"], how="left")

COST = 0.00090 + 2 * 0.00005
pool = day[(day["gap"] <= -0.004) & (day["gap"] >= -0.060)
           & (day["prev_ret"] >= -0.05) & day["px931"].notna()].copy()
pool["r"] = pool["px931"] / pool["op"] - 1.0 - COST
print("候选池 {0} 个券·日，{1} 天".format(len(pool), pool["d"].nunique()))


def portfolio(sel_func, topn=10, deploy=0.90):
    rows = []
    for dt, gg in pool.groupby("d"):
        pick = sel_func(gg, topn)
        if len(pick) == 0:
            rows.append((dt, 0.0, 0))
            continue
        rows.append((dt, float(pick["r"].mean() * deploy * min(len(pick), topn) / topn), len(pick)))
    eq = pd.DataFrame(rows, columns=["d", "ret", "n"]).sort_values("d")
    n = len(eq)
    mu, sd = eq["ret"].mean(), eq["ret"].std()
    t = mu / sd * np.sqrt(n)
    cum = (1 + eq["ret"]).cumprod()
    ann = cum.iloc[-1] ** (244.0 / n) - 1
    dd = float((cum / cum.cummax() - 1).min())
    return eq, mu * 1e4, t, ann * 100, dd * 100


def sel_top(gg, k):
    return gg.sort_values("gap").head(k)


eqA, muA, tA, annA, ddA = portfolio(sel_top)
print("\n" + "=" * 80)
print("1) 基准：按 gap 最负取 10 只")
print("=" * 80)
print("日均 {0:.2f}bp  t={1:.2f}  年化 {2:.1f}%  回撤 {3:.2f}%".format(muA, tA, annA, ddA))
print("日收益分布：均值 {0:.1f}bp  标准差 {1:.1f}bp  最小 {2:.1f}bp  最大 {3:.1f}bp"
      .format(eqA["ret"].mean() * 1e4, eqA["ret"].std() * 1e4,
              eqA["ret"].min() * 1e4, eqA["ret"].max() * 1e4))
print("正收益天数 {0}/{1}".format(int((eqA["ret"] > 0).sum()), len(eqA)))
print("单笔收益（去重前）：均值 {0:.1f}bp  标准差 {1:.1f}bp"
      .format(pool["r"].mean() * 1e4, pool["r"].std() * 1e4))

print("\n" + "=" * 80)
print("2) 选券误差：给 gap 加噪声（模拟 09:20 指示价 vs 09:25 成交价的偏差）")
print("=" * 80)
rng = np.random.default_rng(20261212)
for sig in [0.0, 0.0010, 0.0020, 0.0030, 0.0050, 0.0080]:
    res = []
    for rep in range(200):
        def sel_noise(gg, k, s=sig):
            if s == 0:
                return gg.sort_values("gap").head(k)
            g2 = gg.copy()
            g2["gn"] = g2["gap"] + rng.normal(0, s, len(g2))
            return g2.sort_values("gn").head(k)
        _, mu, tv, ann, dd = portfolio(sel_noise)
        res.append((mu, tv, ann))
    res = np.array(res)
    print("噪声 {0:4.1f}bp -> 日均 {1:7.2f}bp (p10 {2:6.2f})  t={3:5.2f}  年化 {4:7.1f}%"
          .format(sig * 1e4, res[:, 0].mean(), np.percentile(res[:, 0], 10),
                  res[:, 1].mean(), res[:, 2].mean()))

print("\n" + "=" * 80)
print("3) 完全不选券：在跳空池里随机抽 10 只（1000 次）")
print("=" * 80)
res = []
for rep in range(1000):
    def sel_rand(gg, k):
        n = min(k, len(gg))
        return gg.sample(n=n, random_state=int(rng.integers(1 << 30)))
    _, mu, tv, ann, dd = portfolio(sel_rand)
    res.append((mu, tv, ann, dd))
res = np.array(res)
print("日均 {0:.2f}bp (p10 {1:.2f} / p90 {2:.2f})  t 中位 {3:.2f}  年化中位 {4:.1f}%  回撤中位 {5:.1f}%"
      .format(res[:, 0].mean(), np.percentile(res[:, 0], 10), np.percentile(res[:, 0], 90),
              np.median(res[:, 1]), np.median(res[:, 2]), np.median(res[:, 3])))

print("\n" + "=" * 80)
print("4) 只看比 -0.4% 更深的组：按 gap 上限分层")
print("=" * 80)
for lo in [-0.010, -0.015, -0.020, -0.030]:
    sub = pool[(pool["gap"] <= lo)]
    if len(sub) < 50:
        continue
    per = sub.groupby("d")["r"].apply(lambda s: s.sort_values().head(10).mean())
    n = len(per)
    print("gap <= {0:5.1f}%  天数 {1:3d}  日均 {2:7.2f}bp  t={3:5.2f}"
          .format(lo * 100, n, per.mean() * 1e4, per.mean() / per.std() * np.sqrt(n)))
