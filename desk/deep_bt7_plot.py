# -*- coding: utf-8 -*-
"""收尾：出场价差敏感性 + 出图。"""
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


def run(sp, exit_tag="931", topn=10, deploy=0.90, fee=0.00005):
    rows = []
    for dt, gg in pool.groupby("d"):
        gg = gg.sort_values("gap").head(topn)
        r = gg["px" + exit_tag] / gg["op"] - 1.0 - sp - 2 * fee
        rows.append((dt, float((r * (deploy / topn)).sum())))
    eq = pd.DataFrame(rows, columns=["d", "ret"]).sort_values("d")
    n = len(eq)
    mu, sd = eq["ret"].mean(), eq["ret"].std()
    cum = (1 + eq["ret"]).cumprod()
    return eq, mu * 1e4, mu / sd * np.sqrt(n), (cum.iloc[-1] ** (244.0 / n) - 1) * 100, float((cum / cum.cummax() - 1).min()) * 100


print("=" * 70)
print("出场价差敏感性（09:31 出场）")
print("=" * 70)
for sp in [0.0000, 0.0005, 0.0009, 0.0014, 0.0020, 0.0030]:
    eq, mu, t, ann, dd = run(sp)
    print("出场价差 {0:4.1f}bp -> 日均 {1:6.2f}bp  t={2:5.2f}  年化 {3:7.1f}%  回撤 {4:5.1f}%"
          .format(sp * 1e4, mu, t, ann, dd))

print("\n" + "=" * 70)
print("佣金敏感性（双边，出场价差固定 9bp）")
print("=" * 70)
for fee in [0.00000, 0.00005, 0.00010, 0.00050, 0.00100]:
    eq, mu, t, ann, dd = run(0.0009, fee=fee)
    print("单边佣金 {0:5.2f}bp -> 日均 {1:6.2f}bp  t={2:5.2f}  年化 {3:7.1f}%"
          .format(fee * 1e4, mu, t, ann))

print("\n" + "=" * 70)
print("仓位敏感性（09:31 出场，价差 9bp）")
print("=" * 70)
for dp in [0.45, 0.60, 0.75, 0.90, 1.00]:
    eq, mu, t, ann, dd = run(0.0009, deploy=dp)
    print("仓位 {0:4.0f}% -> 日均 {1:6.2f}bp  t={2:5.2f}  年化 {3:7.1f}%  回撤 {4:5.1f}%"
          .format(dp * 100, mu, t, ann, dd))

# ---------- 出图 ----------
eqA, muA, tA, annA, ddA = run(0.0009, "931")
eqB, muB, tB, annB, ddB = run(0.0009 + 0.0039, "1030")

fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
ax = axes[0]
ax.plot(eqA["d"], (1 + eqA["ret"]).cumprod(), color="#c0392b", lw=2, label="A 竞价进场 / 09:31 出场")
ax.plot(eqB["d"], (1 + eqB["ret"]).cumprod(), color="#7f8c8d", lw=1.6, ls="--", label="B 09:30:05 进场 / 10:30 出场")
ax.axhline(1.0, color="#bbb", lw=0.8)
ax.set_title("净值：进场方式决定生死")
ax.set_ylabel("净值（初始 1）")
ax.legend(fontsize=9)
ax.grid(alpha=0.25)

ax = axes[1]
labels = ["竞价进场\n09:31 出场", "竞价进场\n10:30 出场", "09:30:05 进场\n09:31 出场"]
mus = [muA, 36.43, -2.67]
ts = [tA, 2.90, -0.62]
bars = ax.bar(labels, mus, color=["#c0392b", "#e67e22", "#7f8c8d"], width=0.55)
for b, m, tv in zip(bars, mus, ts):
    ax.text(b.get_x() + b.get_width() / 2, m + (1.2 if m > 0 else -3.0),
            "{0:.1f}bp\nt={1:.2f}".format(m, tv), ha="center", va="bottom" if m > 0 else "top", fontsize=9)
ax.axhline(0, color="#333", lw=0.9)
ax.set_title("日均收益：同一套选券，只改进场方式")
ax.set_ylabel("日均 bp（90% 仓位，扣成本）")
ax.grid(alpha=0.25, axis="y")

plt.tight_layout()
p1 = os.path.join(OUT, "deep_bt_entry.png")
plt.savefig(p1, dpi=150)
plt.close()

# 日内曲线
mm = mn.merge(pool[["sym", "d"]], on=["sym", "d"], how="inner").merge(
    pool[["sym", "d", "op"]], on=["sym", "d"], how="left")
mm["r"] = mm["c"] / mm["op"] - 1.0
cur = mm.groupby("hhmm")["r"].mean()
cur = cur[cur.index <= 1500]

fig, ax = plt.subplots(figsize=(10, 4.2))
x = [i * 1.0 for i in range(len(cur))]
ax.plot(x, cur.values * 1e4, color="#c0392b", lw=1.8)
tick_pos = [list(cur.index).index(h) for h in [931, 1000, 1030, 1100, 1130, 1330, 1400, 1500] if h in list(cur.index)]
tick_lab = ["09:31", "10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "15:00"][:len(tick_pos)]
ax.set_xticks(tick_pos)
ax.set_xticklabels(tick_lab, fontsize=9)
ax.axhline(0, color="#888", lw=0.8)
ax.axvline(list(cur.index).index(931), color="#2980b9", lw=1.0, ls=":")
ax.annotate("09:31 已达 {0:.0f}bp".format(cur.iloc[0] * 1e4), xy=(0, cur.iloc[0] * 1e4),
            xytext=(8, cur.iloc[0] * 1e4 + 6), fontsize=9, color="#2980b9")
ax.set_title("入选券从集合竞价价算起的日内平均收益（105 日）")
ax.set_ylabel("bp")
ax.grid(alpha=0.25)
plt.tight_layout()
p2 = os.path.join(OUT, "deep_bt_intraday.png")
plt.savefig(p2, dpi=150)
plt.close()
print("\n图已保存：\n  {0}\n  {1}".format(p1, p2))
