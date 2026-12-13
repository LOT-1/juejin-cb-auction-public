# -*- coding: utf-8 -*-
"""深度回测 最终层：把进场价拆成「竞价价」和「连续竞价价」，重算。

模式 A（竞价进场）：以集合竞价成交价买入 —— 靠集合竞价限价单实现，
                     限价 = 昨收 x (1+GAP_HI) 天然完成跳空筛选。
模式 B（09:30:05 进场）：按实测溢价买入。跳空券卖一约在竞价价 +48bp。
"""
import os
import numpy as np
import pandas as pd

pd.set_option("display.width", 240)
BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")
TICK = os.path.join(BASE, r"tick\cb_tick_5d.parquet")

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

for tag, h in {"931": 931, "935": 935, "945": 945, "1000": 1000, "1030": 1030}.items():
    s = mn.loc[mn["hhmm"] == h, ["sym", "d", "c"]].drop_duplicates(["sym", "d"])
    day = day.merge(s.rename(columns={"c": "px" + tag}), on=["sym", "d"], how="left")

print("=" * 86)
print("一、跳空分组的开盘后走势（全部券·日，从竞价价算起）")
print("=" * 86)
day["bk"] = pd.cut(day["gap"] * 100, [-99, -3, -2, -1.5, -1, -0.4, 0, 1, 3, 99],
                   labels=["<-3%", "-3~-2", "-2~-1.5", "-1.5~-1", "-1~-0.4",
                           "-0.4~0", "0~1", "1~3", ">3%"])
tab = day.groupby("bk").agg(
    n=("gap", "size"),
    to931=("px931", lambda s: np.nan),
)
rows = []
for b, gg in day.groupby("bk"):
    rows.append((str(b), len(gg),
                 (gg["px931"] / gg["op"] - 1).mean() * 1e4,
                 (gg["px945"] / gg["op"] - 1).mean() * 1e4,
                 (gg["px1030"] / gg["op"] - 1).mean() * 1e4,
                 (gg["cl"] / gg["op"] - 1).mean() * 1e4))
tt = pd.DataFrame(rows, columns=["跳空分组", "样本", "到09:31", "到09:45", "到10:30", "到收盘"])
print(tt.round(1).to_string(index=False))
print("（单位 bp，均为从集合竞价价算起）")

print("\n" + "=" * 86)
print("二、第一分钟的真实价差（tick 实测，09:30:00~09:31:00）")
print("=" * 86)
t = pd.read_parquet(TICK, columns=["sym", "ts", "bp0", "ap0"])
t = t[(t["bp0"] > 0) & (t["ap0"] > 0)]
th = t["ts"].dt.hour * 3600 + t["ts"].dt.minute * 60 + t["ts"].dt.second
t = t[(th >= 9 * 3600 + 30 * 60) & (th < 9 * 3600 + 32 * 60)].copy()
t["sp"] = (t["ap0"] - t["bp0"]) / ((t["ap0"] + t["bp0"]) / 2.0)
print("09:30~09:32 买卖价差：中位 {0:.1f}bp  p75 {1:.1f}bp  p90 {2:.1f}bp"
      .format(t["sp"].median() * 1e4, np.percentile(t["sp"], 75) * 1e4,
              np.percentile(t["sp"], 90) * 1e4))

FEE = 0.00005
SP931 = 0.00090     # 09:31 卖出付半价差，取偏保守
SP1030 = 0.00057


def bt(entry_mode, exit_tag, topn=10, deploy=0.90, prem=0.0, cost_exit=None):
    d = day[(day["gap"] <= -0.004) & (day["gap"] >= -0.060) & (day["prev_ret"] >= -0.05)].copy()
    d = d[d["px" + exit_tag].notna()]
    ce = SP931 if exit_tag in ("931", "935", "945") else SP1030
    if exit_tag == "1000":
        ce = 0.00060
    if cost_exit is not None:
        ce = cost_exit
    rows = []
    for dt, gg in d.groupby("d"):
        gg = gg.sort_values("gap").head(topn)
        if entry_mode == "auc":
            ent = gg["op"].values
        else:
            ent = gg["op"].values * (1.0 + prem)
        r = gg["px" + exit_tag].values / ent - 1.0 - ce - 2 * FEE
        w = deploy / float(topn)
        rows.append((dt, float((r * w).sum()), len(gg)))
    eq = pd.DataFrame(rows, columns=["d", "ret", "n"]).sort_values("d")
    n = len(eq)
    mu, sd = eq["ret"].mean(), eq["ret"].std()
    tval = mu / sd * np.sqrt(n) if sd > 0 else 0.0
    cum = (1 + eq["ret"]).cumprod()
    ann = cum.iloc[-1] ** (244.0 / n) - 1 if cum.iloc[-1] > 0 else -1.0
    dd = float((cum / cum.cummax() - 1).min())
    h = n // 2
    return {"days": n, "mu": mu * 1e4, "t": tval, "ann": ann * 100, "dd": dd * 100,
            "h1": eq["ret"].iloc[:h].mean() * 1e4, "h2": eq["ret"].iloc[h:].mean() * 1e4,
            "hit": float((eq["ret"] > 0).mean()) * 100, "eq": eq}


print("\n" + "=" * 86)
print("三、两种进场模式 x 出场时点（topn=10，90% 仓，扣各自价差与佣金）")
print("=" * 86)
print("{0:<18}{1:>10}{2:>8}{3:>11}{4:>10}{5:>9}{6:>9}{7:>8}".format(
    "模式/出场", "日均bp", "t", "年化%", "回撤%", "胜率%", "前半", "后半"))
for mode, lab, pm in [("auc", "A 竞价进场", 0.0), ("c05", "B 09:30:05进场", 0.0048)]:
    for et in ["931", "935", "945", "1000", "1030"]:
        r = bt(mode, et, prem=pm)
        print("{0:<18}{1:>10.2f}{2:>8.2f}{3:>11.1f}{4:>10.1f}{5:>9.1f}{6:>9.1f}{7:>8.1f}".format(
            lab + " / " + et[:2] + ":" + et[2:], r["mu"], r["t"], r["ann"], r["dd"],
            r["hit"], r["h1"], r["h2"]))

print("\n" + "=" * 86)
print("四、B 模式（09:30:05 进场）在不同入场溢价下的结果：出场固定 09:31")
print("=" * 86)
for pm in [0.0, 0.0011, 0.0020, 0.0030, 0.0039, 0.0048, 0.0060]:
    r = bt("c05", "931", prem=pm)
    print("入场溢价 {0:5.1f}bp -> 日均 {1:7.2f}bp  t={2:5.2f}  年化 {3:8.1f}%"
          .format(pm * 1e4, r["mu"], r["t"], r["ann"]))

print("\n" + "=" * 86)
print("五、A 模式（竞价进场 / 09:31 出场）分月与自举")
print("=" * 86)
best = bt("auc", "931")
eq = best["eq"].copy()
eq["ym"] = eq["d"].dt.to_period("M")
mo2 = eq.groupby("ym")["ret"].agg(["count", "mean", "sum"])
mo2["mean_bp"] = mo2["mean"] * 1e4
mo2["sum_pct"] = mo2["sum"] * 100
print(mo2[["count", "mean_bp", "sum_pct"]].round(2).to_string())


def block_boot(rets, block=5, nrep=2000, seed=7):
    rng = np.random.default_rng(seed)
    r = np.asarray(rets, float)
    N = len(r)
    nb = int(np.ceil(N / float(block)))
    out = []
    for _ in range(nrep):
        st = rng.integers(0, N - block + 1, nb)
        s = np.concatenate([r[i:i + block] for i in st])[:N]
        c = np.prod(1 + s)
        out.append(c ** (244.0 / N) - 1 if c > 0 else -1.0)
    return np.array(out)


a = block_boot(eq.sort_values("d")["ret"].values)
print("\n5 日分块自举 2000 次：年化 p5 {0:.1f}%  p50 {1:.1f}%  p95 {2:.1f}%  为负概率 {3:.1f}%"
      .format(np.percentile(a, 5) * 100, np.percentile(a, 50) * 100,
              np.percentile(a, 95) * 100, float((a < 0).mean()) * 100))
