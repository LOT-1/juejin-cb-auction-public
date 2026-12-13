# -*- coding: utf-8 -*-
"""01 A 引擎：量比阈值扫描 + 组合过滤 + 逐年稳定性。"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
COLS = ["symbol", "date", "open", "high", "low", "close", "pc", "ret", "lim_px",
        "zt", "streak", "amt20", "vr", "open_gap", "yizi", "n_open"]
df = pq.read_table(P, columns=COLS).to_pandas()
df["date"] = pd.to_datetime(df["date"])
df["year"] = df["date"].dt.year
df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
df["streak_prev"] = df.groupby("symbol")["streak"].shift(1).fillna(0)

COST = 0.0013
base = (df["pc"] >= 2.0) & (df["amt20"] >= 2e7) & df["n_open"].notna() & df["lim_px"].notna()
touch = (base & (~df["yizi"]) & (df["high"] >= df["lim_px"] - 1e-6))
NDAYS = df["date"].nunique()
df["net"] = df["n_open"] / df["lim_px"] - 1.0 - COST


def rep(mask, label):
    s = df.loc[mask, "net"].dropna()
    if len(s) < 30:
        print("%-38s n=%-5d 样本不足" % (label, len(s)))
        return
    t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    seal = df.loc[mask, "zt"].mean() * 100
    print("%-38s n=%-5d 笔/日 %4.2f %+7.3f%% t=%6.2f 封住率 %5.1f%%"
          % (label, len(s), len(s) / NDAYS, s.mean() * 100, t, seal))


print("=" * 100)
print("【1】昨日连板数 × 量比阈值（买价=涨停价，触及即成交，成本 13bp）")
print("=" * 100)
print("%-38s %-6s %-7s %-9s %-7s" % ("", "n", "笔/日", "均值", "t"))
for sp, spn in [((0,), "首板(昨0板)"), ((1,), "昨1板→今日2板"), ((2,), "昨2板→今日3板"),
                ((1, 2), "2-3板合计")]:
    print("\n  --- %s ---" % spn)
    m0 = touch & df["streak_prev"].isin(list(sp))
    rep(m0, "    无量比过滤")
    for th in [1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5, 3.0]:
        rep(m0 & (df["vr"] <= th), "    vr <= %.1f" % th)

print("\n" + "=" * 100)
print("【2】最佳档（2-3板 & vr<=2）逐年")
print("=" * 100)
best = touch & df["streak_prev"].isin([1, 2]) & (df["vr"] <= 2.0)
sub = df.loc[best].copy()
for y, g in sub.groupby("year")["net"]:
    g = g.dropna()
    if len(g) > 20:
        print("   %d  n=%-4d 笔/日%4.1f %+7.3f%%  t=%6.2f 胜率 %5.1f%% 封住率 %5.1f%%"
              % (y, len(g), len(g) / 244, g.mean() * 100,
                 g.mean() / (g.std(ddof=1) / np.sqrt(len(g))),
                 (g > 0).mean() * 100,
                 sub.loc[sub["year"] == y, "zt"].mean() * 100))

print("\n" + "=" * 100)
print("【3】在 vr<=2 之上再加一层：开盘跳空 / 20日成交额")
print("=" * 100)
m = best.copy()
rep(m, "  基准 vr<=2")
for lo, hi in [(-1, 0.0), (0.0, 0.03), (0.03, 0.06), (0.06, 1)]:
    rep(m & (df["open_gap"] >= lo) & (df["open_gap"] < hi), "  open_gap [%.2f,%.2f)" % (lo, hi))
for lo, hi in [(2e7, 1e8), (1e8, 3e8), (3e8, 1e9), (1e9, 1e12)]:
    rep(m & (df["amt20"] >= lo) & (df["amt20"] < hi), "  amt20 [%.0e,%.0e)" % (lo, hi))

print("\n" + "=" * 100)
print("【4】容量与集中度：每天最多 2 只时的组合效果")
print("=" * 100)
cap = df.loc[best].dropna(subset=["net"]).copy()
daily = cap.groupby("date")["net"].agg(["mean", "count"])
for k in [1, 2, 3]:
    d = cap.sort_values("date").groupby("date").apply(
        lambda g: g.nlargest(k, "net")["net"].mean() if len(g) else np.nan).dropna()
    print("  取当日 %d 只：日均 %+6.3f%%  t=%5.2f  有信号的交易日 %d/%d"
          % (k, d.mean() * 100, d.mean() / (d.std(ddof=1) / np.sqrt(len(d))),
             len(d), NDAYS))
print("  每日信号数分布：中位 %.0f  p90 %.0f  最多 %.0f"
      % (daily["count"].median(), daily["count"].quantile(.9), daily["count"].max()))

print("\n" + "=" * 100)
print("【5】如果只做 1 只（最集中）——对应 100 万本金 18%% 仓位")
print("=" * 100)
d1 = cap.groupby("date").apply(lambda g: g.nlargest(1, "net")["net"].iloc[0]).dropna()
print("  日均有信号 %.2f 天/周，单笔均值 %+6.3f%%，按 18%% 仓位折算日均 %+6.3f%%"
      % (len(d1) / NDAYS * 5, d1.mean() * 100, d1.mean() * 0.18 * 100))
