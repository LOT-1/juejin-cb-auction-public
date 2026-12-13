# -*- coding: utf-8 -*-
"""重画两张图：左=净值对照，右=日内曲线（top-10 vs 全候选池）。"""
import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import rcParams

rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
rcParams["axes.unicode_minus"] = False

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")
OUT = os.path.join(BASE, "hf")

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
for tag, h in {"931": 931, "1030": 1030}.items():
    s = mn.loc[mn["hhmm"] == h, ["sym", "d", "c"]].drop_duplicates(["sym", "d"])
    day = day.merge(s.rename(columns={"c": "px" + tag}), on=["sym", "d"], how="left")

pool = day[(day["gap"] <= -0.004) & (day["gap"] >= -0.060)
           & (day["prev_ret"] >= -0.05) & day["px931"].notna()].copy()
top = pool.sort_values(["d", "gap"]).groupby("d").head(10).copy()

plt.rcParams["axes.titlesize"] = 12


def curve(df, sp, exit_tag, topn=10, deploy=0.90, fee=0.00005):
    if topn:
        df = df.sort_values(["d", "gap"]).groupby("d").head(topn)
    rows = []
    for dt, gg in df.groupby("d"):
        r = gg["px" + exit_tag] / gg["op"] - 1.0 - sp - 2 * fee
        rows.append((dt, float((r * (deploy / 10.0)).sum())))
    eq = pd.DataFrame(rows, columns=["d", "ret"]).sort_values("d")
    return eq


eqA = curve(pool, 0.0009, "931")
eqB = curve(pool, 0.0009 + 0.0039, "1030")

fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0))
ax = axes[0]
ax.plot(eqA["d"], (1 + eqA["ret"]).cumprod(), color="#c0392b", lw=2.2,
        label="A 集合竞价进场 → 09:31 卖出")
ax.plot(eqB["d"], (1 + eqB["ret"]).cumprod(), color="#7f8c8d", lw=1.7, ls="--",
        label="B 09:30:05 进场 → 10:30 卖出")
ax.axhline(1.0, color="#ccc", lw=0.8)
ax.set_title("同一套选券，两种进场方式")
ax.set_ylabel("净值（初始 1.0）")
ax.legend(fontsize=9, loc="upper left")
ax.grid(alpha=0.25)

ax = axes[1]
labs = ["竞价进场\n09:31 卖", "竞价进场\n10:30 卖", "09:30:05 进\n09:31 卖"]
mus = [34.42, 36.43, -2.67]
ts = [7.77, 2.90, -0.62]
cols = ["#c0392b", "#e67e22", "#7f8c8d"]
bars = ax.bar(range(3), mus, color=cols, width=0.5)
for i, (m, tv) in enumerate(zip(mus, ts)):
    y = m + 1.5 if m > 0 else m - 1.5
    va = "bottom" if m > 0 else "top"
    ax.text(i, y, "{0:+.1f}bp\nt={1:.2f}".format(m, tv), ha="center", va=va, fontsize=9.5)
ax.set_xticks(range(3))
ax.set_xticklabels(labs, fontsize=9)
ax.axhline(0, color="#333", lw=0.9)
ax.set_ylim(-12, 46)
ax.set_title("日均收益（90% 仓位，已扣成本）")
ax.set_ylabel("bp / 日")
ax.grid(alpha=0.25, axis="y")
plt.tight_layout()
p1 = os.path.join(OUT, "deep_bt_entry.png")
plt.savefig(p1, dpi=150)
plt.close()

# 日内
m_all = mn.merge(pool[["sym", "d"]], on=["sym", "d"], how="inner")
m_all = m_all.merge(day[["sym", "d", "op"]], on=["sym", "d"], how="left")
m_all["r"] = m_all["c"] / m_all["op"] - 1.0
c_all = m_all.groupby("hhmm")["r"].mean()

m_top = mn.merge(top[["sym", "d"]], on=["sym", "d"], how="inner")
m_top = m_top.merge(day[["sym", "d", "op"]], on=["sym", "d"], how="left")
m_top["r"] = m_top["c"] / m_top["op"] - 1.0
c_top = m_top.groupby("hhmm")["r"].mean()

fig, ax = plt.subplots(figsize=(10.5, 4.4))
ax.plot(range(len(c_top)), c_top.values * 1e4, color="#c0392b", lw=2.0, label="实际入选的 10 只（最跌）")
ax.plot(range(len(c_all)), c_all.values * 1e4, color="#2980b9", lw=1.5, ls="--", label="全部跳空候选（平均）")
idx = list(c_top.index)
ax.set_xticks([idx.index(h) for h in [931, 1000, 1030, 1100, 1130, 1330, 1400, 1500] if h in idx])
ax.set_xticklabels(["09:31", "10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "15:00"], fontsize=9)
ax.axhline(0, color="#888", lw=0.8)
ax.set_title("从集合竞价成交价算起的平均收益（105 个交易日）")
ax.set_ylabel("bp")
ax.legend(fontsize=9)
ax.grid(alpha=0.25)
plt.tight_layout()
p2 = os.path.join(OUT, "deep_bt_intraday.png")
plt.savefig(p2, dpi=150)
plt.close()

print("top-10 在 09:31 平均 {0:.1f}bp，10:30 平均 {1:.1f}bp，收盘 {2:.1f}bp".format(
    c_top.loc[931] * 1e4, c_top.loc[1030] * 1e4, c_top.loc[1500] * 1e4))
print("全部候选 09:31 {0:.1f}bp，10:30 {1:.1f}bp".format(c_all.loc[931] * 1e4, c_all.loc[1030] * 1e4))
print("图已保存：\n  {0}\n  {1}".format(p1, p2))
