# -*- coding: utf-8 -*-
"""深度回测 第一层：先审回测本身有没有高估。

疑点：grid_a_realcost.py 里每日收益 = 入选券收益的等权均值，等于假设
"全部资金平均押在 topn 只上"，且 topn=30 时等于 300% 仓位。
生产实际是 10 只、每只 9%、合计 90%，剩余 10% 现金。
本脚本用真实资金占用重算，并做分段、成本压力、容量、IC 扫描。
"""
import os
import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "h", "l", "c", "vol", "amt"])
mn["d"] = pd.to_datetime(mn["date"])
mn = mn.sort_values(["sym", "d", "mi"]).reset_index(drop=True)

g = mn.groupby(["sym", "d"])
day = g.agg(open=("o", "first"), close=("c", "last"), hi=("h", "max"),
            lo=("l", "min"), amt=("amt", "sum"), vol=("vol", "sum")).reset_index()
day = day.sort_values(["sym", "d"]).reset_index(drop=True)
by = day.groupby("sym")
day["prev"] = by["close"].shift(1)
day["prev2"] = by["close"].shift(2)
day["prev_amt"] = by["amt"].shift(1)
day["rng_p"] = (by["hi"].shift(1) - by["lo"].shift(1)) / by["close"].shift(1)
day["ret5"] = by["close"].shift(1) / by["close"].shift(6) - 1.0
day["gap"] = day["open"] / day["prev"] - 1.0
day["prev_ret"] = day["prev"] / day["prev2"] - 1.0

EXITS = {"1000": 1000, "1015": 1015, "1030": 1030, "1045": 1045,
         "1100": 1100, "1124": 1124, "1300": 1300, "1400": 1400}
for tag, h in EXITS.items():
    s = mn.loc[mn["hhmm"] == h, ["sym", "d", "c"]].drop_duplicates(["sym", "d"])
    s = s.rename(columns={"c": "px" + tag})
    day = day.merge(s, on=["sym", "d"], how="left")

day["dow"] = day["d"].dt.weekday
day = day[(day["dow"] < 5)].dropna(subset=["prev", "prev2"]).reset_index(drop=True)

ENTRY_SP = 0.00116
EXIT_SP = {"1015": 0.00058, "1030": 0.00057, "1045": 0.00055,
           "1100": 0.00053, "1124": 0.00051, "1300": 0.00051,
           "1400": 0.00051, "1000": 0.00060}
FEE = 0.00005

print("样本：{0} 个交易日，{1} 只券".format(day["d"].nunique(), day["sym"].nunique()))
print("日期：{0} ~ {1}".format(day["d"].min().date(), day["d"].max().date()))


def pool(ghi, glo, rfloor, exit_tag):
    d = day[(day["gap"] <= ghi) & (day["gap"] >= glo) & (day["prev_ret"] >= rfloor)]
    return d[d["px" + exit_tag].notna()].copy()


def curve(eq, n_days):
    cum = (1 + eq).cumprod()
    ann = cum.iloc[-1] ** (244.0 / n_days) - 1 if cum.iloc[-1] > 0 else -1.0
    dd = float((cum / cum.cummax() - 1).min())
    return cum, ann, dd


def run(ghi=-0.004, glo=-0.060, topn=10, exit_tag="1030", cost=None,
        rfloor=-0.05, deploy=0.90, score=None, asc=False, ret_detail=False):
    d = pool(ghi, glo, rfloor, exit_tag)
    if cost is None:
        cost = ENTRY_SP + EXIT_SP[exit_tag] + 2 * FEE
    rows, picks = [], []
    for dt, gg in d.groupby("d"):
        if score is None:
            gg = gg.sort_values("gap")
        else:
            gg = gg.sort_values(score, ascending=asc)
        gg = gg.head(topn)
        r = gg["px" + exit_tag] / gg["open"] - 1.0 - cost
        w = deploy / float(topn)
        rows.append((dt, float((r * w).sum()), len(gg), float(r.mean())))
        if ret_detail:
            picks.append((dt, gg["sym"].tolist(), r.tolist()))
    eq = pd.DataFrame(rows, columns=["d", "ret", "n", "trade_mean"]).sort_values("d")
    n = len(eq)
    if n < 30:
        return None
    cum, ann, dd = curve(eq["ret"], n)
    mu = eq["ret"].mean()
    t = mu / eq["ret"].std() * np.sqrt(n) if eq["ret"].std() > 0 else 0.0
    h = n // 2
    out = {"days": n, "mu_bp": mu * 1e4, "t": t,
           "h1": eq["ret"].iloc[:h].mean() * 1e4, "h2": eq["ret"].iloc[h:].mean() * 1e4,
           "ann": ann, "dd": dd, "avg_n": eq["n"].mean(),
           "trade_bp": eq["trade_mean"].mean() * 1e4,
           "hit": float((eq["ret"] > 0).mean()), "eq": eq}
    if ret_detail:
        out["picks"] = picks
    return out


print("\n" + "=" * 78)
print("一、口径对照：等权均值（旧）vs 真实资金占用（新）")
print("=" * 78)
for tn in [5, 10, 20, 30]:
    old = run(topn=tn, deploy=1.0)
    new = run(topn=tn, deploy=0.90)
    print("topn={0:<3d} 旧口径均值 {1:7.2f}bp t={2:5.2f} 年化 {3:8.1f}%   |   "
          "新口径(90%仓) {4:7.2f}bp t={5:5.2f} 年化 {6:8.1f}%  日均入选 {7:.1f} 只"
          .format(tn, old["mu_bp"], old["t"], old["ann"] * 100,
                  new["mu_bp"], new["t"], new["ann"] * 100, new["avg_n"]))

print("\n" + "=" * 78)
print("二、生产参数（topn=10 / 10:30 出场 / 90% 仓）分段表现")
print("=" * 78)
b = run()
eq = b["eq"].copy()
print("全样本 {0} 天  日均 {1:.2f}bp  t={2:.2f}  年化 {3:.1f}%  回撤 {4:.1f}%  胜率 {5:.1f}%  日均入选 {6:.1f} 只"
      .format(b["days"], b["mu_bp"], b["t"], b["ann"] * 100, b["dd"] * 100, b["hit"] * 100, b["avg_n"]))
print("前半段 {0:.2f}bp / 后半段 {1:.2f}bp".format(b["h1"], b["h2"]))
eq["ym"] = eq["d"].dt.to_period("M")
mo = eq.groupby("ym")["ret"].agg(["count", "mean", "sum"])
mo["mean_bp"] = mo["mean"] * 1e4
mo["sum_pct"] = mo["sum"] * 100
print("\n分月：")
print(mo[["count", "mean_bp", "sum_pct"]].round(2).to_string())

print("\n" + "=" * 78)
print("三、成本压力：往返成本从 10bp 扫到 40bp")
print("=" * 78)
base_cost = ENTRY_SP + EXIT_SP["1030"] + 2 * FEE
print("当前假设往返 {0:.2f}bp（跳空券卖一溢价 11.6 + 出场价差 5.7 + 佣金双侧 1.0）"
      .format(base_cost * 1e4))
for c in [0.0005, 0.0010, 0.0015, base_cost, 0.0020, 0.0025, 0.0030, 0.0040]:
    r = run(cost=c)
    print("往返 {0:5.1f}bp -> 日均 {1:7.2f}bp  t={2:5.2f}  年化 {3:8.1f}%"
          .format(c * 1e4, r["mu_bp"], r["t"], r["ann"] * 100))

print("\n" + "=" * 78)
print("四、容量：单笔 9 万元 vs 09:30 第一分钟成交额")
print("=" * 78)
b2 = run(ret_detail=True)
picks = b2["picks"]
first = mn[mn["hhmm"] == 931][["sym", "d", "amt"]].rename(columns={"amt": "amt1"})
amt_map = {(r.sym, r.d): r.amt1 for r in first.itertuples()}
shares = []
for dt, syms, rs in picks:
    for s in syms:
        a = amt_map.get((s, dt), np.nan)
        if a and a > 0:
            shares.append(90000.0 / a)
shares = np.array(shares)
if len(shares):
    print("样本 {0} 笔；单笔 9 万占首分钟成交额：p10 {1:.1f}%  p50 {2:.1f}%  p90 {3:.1f}%  超过 20% 的比例 {4:.1f}%"
          .format(len(shares), np.percentile(shares, 10) * 100, np.percentile(shares, 50) * 100,
                  np.percentile(shares, 90) * 100, float((shares > 0.2).mean()) * 100))
    q = np.percentile(shares, 90)
    print("若把单笔压到 5 万（合计 45 万仓），p90 降到 {0:.1f}%".format(q * 0.5556 * 100))

print("\n" + "=" * 78)
print("五、IC 扫描：在跳空池内部，哪些特征能预测到 10:30 的收益")
print("=" * 78)
d10 = pool(-0.004, -0.060, -0.05, "1030")
d10["fwd"] = d10["px1030"] / d10["open"] - 1.0
feats = ["gap", "prev_ret", "rng_p", "ret5", "prev_amt", "open"]
rows = []
for f in feats:
    ics = []
    for dt, gg in d10.groupby("d"):
        gg = gg.dropna(subset=[f, "fwd"])
        if len(gg) < 8:
            continue
        ic = gg[f].rank().corr(gg["fwd"].rank())
        if not np.isnan(ic):
            ics.append(ic)
    ics = np.array(ics)
    rows.append((f, len(ics), ics.mean(), ics.mean() / ics.std() * np.sqrt(len(ics)) if ics.std() > 0 else 0,
                 float((ics > 0).mean())))
ic = pd.DataFrame(rows, columns=["feature", "days", "IC", "t", "pos_rate"])
print(ic.round(4).to_string(index=False))
print("\n注：IC 为正 = 该特征越大，到 10:30 的收益越高。gap 为负值，"
      "IC 为正意味着跳空越浅（越接近 0）反而越好。")
