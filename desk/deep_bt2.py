# -*- coding: utf-8 -*-
"""深度回测 第二层：收益从哪来、稳不稳、参数是高原还是尖峰。

A 出场时点曲线（10:00 -> 14:00）
B 收益集中度（去掉最好的几天还剩多少）
C 分块自举（5 日一块，2000 次）给年化的置信区间
D 参数敏感性曲面（是不是尖峰拟合）
E 市场状态过滤（广度、离散度、指数趋势、候选数）
"""
import os
import numpy as np
import pandas as pd

pd.set_option("display.width", 240)
BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "h", "l", "c", "vol", "amt"])
mn["d"] = pd.to_datetime(mn["date"])
mn = mn.sort_values(["sym", "d", "mi"]).reset_index(drop=True)

g = mn.groupby(["sym", "d"])
day = g.agg(open=("o", "first"), close=("c", "last"), hi=("h", "max"),
            lo=("l", "min"), amt=("amt", "sum")).reset_index()
day = day.sort_values(["sym", "d"]).reset_index(drop=True)
by = day.groupby("sym")
day["prev"] = by["close"].shift(1)
day["prev2"] = by["close"].shift(2)
day["gap"] = day["open"] / day["prev"] - 1.0
day["prev_ret"] = day["prev"] / day["prev2"] - 1.0
day["dret"] = day["close"] / day["prev"] - 1.0
day["dow"] = day["d"].dt.weekday
day = day[(day["dow"] < 5)].dropna(subset=["prev", "prev2"]).reset_index(drop=True)

EXITS = {"1000": 1000, "1015": 1015, "1030": 1030, "1045": 1045,
         "1100": 1100, "1124": 1124, "1300": 1300, "1400": 1400}
for tag, h in EXITS.items():
    s = mn.loc[mn["hhmm"] == h, ["sym", "d", "c"]].drop_duplicates(["sym", "d"])
    day = day.merge(s.rename(columns={"c": "px" + tag}), on=["sym", "d"], how="left")

ENTRY_SP = 0.00116
EXIT_SP = {"1000": 0.00060, "1015": 0.00058, "1030": 0.00057, "1045": 0.00055,
           "1100": 0.00053, "1124": 0.00051, "1300": 0.00051, "1400": 0.00051}
FEE = 0.00005

# 市场状态（当日 09:30 可知）
idx = day.groupby("d")["dret"].mean().rename("idx")
reg = pd.DataFrame(idx)
reg["idx5"] = reg["idx"].rolling(5).sum()
reg["idx20"] = reg["idx"].rolling(20).sum()
gstat = day.groupby("d")["gap"].agg(med="median", disp="std")
ncan = day[(day["gap"] <= -0.004) & (day["gap"] >= -0.060)].groupby("d").size().rename("ncan")
reg = reg.join(gstat).join(ncan)
reg["ncan"] = reg["ncan"].fillna(0)


def run(ghi=-0.004, glo=-0.060, topn=10, exit_tag="1030", cost=None,
        rfloor=-0.05, deploy=0.90, daymask=None):
    d = day[(day["gap"] <= ghi) & (day["gap"] >= glo) & (day["prev_ret"] >= rfloor)]
    d = d[d["px" + exit_tag].notna()]
    if cost is None:
        cost = ENTRY_SP + EXIT_SP[exit_tag] + 2 * FEE
    rows = []
    for dt, gg in d.groupby("d"):
        if daymask is not None and not daymask.get(dt, True):
            rows.append((dt, 0.0, 0))
            continue
        gg = gg.sort_values("gap").head(topn)
        r = gg["px" + exit_tag] / gg["open"] - 1.0 - cost
        rows.append((dt, float((r * (deploy / float(topn))).sum()), len(gg)))
    eq = pd.DataFrame(rows, columns=["d", "ret", "n"]).sort_values("d")
    n = len(eq)
    mu = eq["ret"].mean()
    sd = eq["ret"].std()
    t = mu / sd * np.sqrt(n) if sd > 0 else 0.0
    cum = (1 + eq["ret"]).cumprod()
    ann = cum.iloc[-1] ** (244.0 / n) - 1 if cum.iloc[-1] > 0 else -1.0
    dd = float((cum / cum.cummax() - 1).min())
    h = n // 2
    return {"days": n, "mu_bp": mu * 1e4, "t": t, "ann": ann, "dd": dd,
            "h1": eq["ret"].iloc[:h].mean() * 1e4, "h2": eq["ret"].iloc[h:].mean() * 1e4,
            "eq": eq, "traded": int((eq["n"] > 0).sum())}


print("=" * 84)
print("A、出场时点曲线（topn=10，90% 仓，扣各自时点的价差）")
print("=" * 84)
for tag in ["1000", "1015", "1030", "1045", "1100", "1124", "1300", "1400"]:
    r = run(exit_tag=tag)
    print("{0}  日均 {1:7.2f}bp  t={2:5.2f}  年化 {3:8.1f}%  回撤 {4:6.1f}%  前半 {5:6.1f} / 后半 {6:6.1f}"
          .format(tag[:2] + ":" + tag[2:], r["mu_bp"], r["t"], r["ann"] * 100, r["dd"] * 100, r["h1"], r["h2"]))

print("\n" + "=" * 84)
print("B、收益集中度：去掉最好的 N 天，还剩多少")
print("=" * 84)
b = run()
eq = b["eq"].copy().sort_values("ret", ascending=False)
tot = eq["ret"].sum()
for k in [0, 1, 3, 5, 10, 20]:
    rest = eq.iloc[k:]
    mu = rest["ret"].mean()
    n = len(rest)
    t = mu / rest["ret"].std() * np.sqrt(n) if rest["ret"].std() > 0 else 0
    cum = (1 + rest["ret"]).cumprod()
    ann = cum.iloc[-1] ** (244.0 / n) - 1 if cum.iloc[-1] > 0 else -1
    print("去掉最好 {0:2d} 天 -> 剩 {1:3d} 天  日均 {2:7.2f}bp  t={3:5.2f}  年化 {4:8.1f}%  累计 {5:7.1f}%"
          .format(k, n, mu * 1e4, t, ann * 100, (cum.iloc[-1] - 1) * 100))

print("\n" + "=" * 84)
print("C、5 日分块自举 2000 次：年化的分布")
print("=" * 84)


def block_boot(rets, block=5, nrep=2000, seed=7):
    rng = np.random.default_rng(seed)
    r = np.asarray(rets, dtype=float)
    N = len(r)
    nb = int(np.ceil(N / float(block)))
    anns, means = [], []
    for _ in range(nrep):
        starts = rng.integers(0, N - block + 1, nb)
        s = np.concatenate([r[i:i + block] for i in starts])[:N]
        cum = np.prod(1 + s)
        anns.append(cum ** (244.0 / N) - 1 if cum > 0 else -1.0)
        means.append(s.mean())
    return np.array(anns), np.array(means)


r0 = eq.sort_values("d")["ret"].values
anns, means = block_boot(r0)
print("年化  p5 {0:7.1f}%   p50 {1:7.1f}%   p95 {2:7.1f}%   为负的概率 {3:5.1f}%"
      .format(np.percentile(anns, 5) * 100, np.percentile(anns, 50) * 100,
              np.percentile(anns, 95) * 100, float((anns < 0).mean()) * 100))
print("日均  p5 {0:7.2f}bp  p95 {1:7.2f}bp".format(np.percentile(means, 5) * 1e4,
                                                np.percentile(means, 95) * 1e4))

print("\n" + "=" * 84)
print("D、参数敏感性：ghi（跳空上界）x topn")
print("=" * 84)
print("{0:<12}".format("ghi\\topn") + "".join(["{0:>14}".format("N=" + str(n)) for n in [5, 8, 10, 15]]))
for ghi in [-0.002, -0.004, -0.006, -0.008, -0.010]:
    line = "{0:<12}".format("{0:.1f}%".format(ghi * 100))
    for tn in [5, 8, 10, 15]:
        r = run(ghi=ghi, topn=tn)
        line += "{0:>14}".format("{0:.1f}/{1:.1f}".format(r["mu_bp"], r["t"]))
    print(line)
print("（单元格 = 日均bp / t 值）")

print("\n" + "=" * 84)
print("E、市场状态过滤（过滤条件用 t-1 及更早信息，当日 09:30 可知的除外）")
print("=" * 84)


def mask_from(cond_series):
    return {d: bool(v) for d, v in cond_series.items()}


cands = {
    "不过滤（基准）": None,
    "指数 5 日累计 > 0": (reg["idx5"] > 0),
    "指数 5 日累计 < 0": (reg["idx5"] < 0),
    "指数 20 日累计 > 0（滞后1日）": (reg["idx20"].shift(1) > 0),
    "当日候选 >= 6 只": (reg["ncan"] >= 6),
    "当日候选 >= 10 只": (reg["ncan"] >= 10),
    "当日中位跳空 > -0.3%（非恐慌）": (reg["med"].shift(1) > -0.003),
    "当日跳空离散度 > 中位": (reg["disp"] > reg["disp"].median()),
}
rows = []
for name, cond in cands.items():
    if cond is None:
        r = run()
    else:
        r = run(daymask=mask_from(cond.fillna(False)))
    rows.append((name, r["days"], r["traded"], r["mu_bp"], r["t"], r["ann"] * 100,
                 r["dd"] * 100, r["h1"], r["h2"]))
res = pd.DataFrame(rows, columns=["过滤条件", "天数", "有交易天数", "日均bp", "t", "年化%", "回撤%", "前半", "后半"])
print(res.round(2).to_string(index=False))
