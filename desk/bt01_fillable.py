# -*- coding: utf-8 -*-
"""01：只测"一定买得到"的模式——收盘买（收盘永远有成交量），次日开盘卖。

封死的涨停板买不到；能在收盘买到的，只有已经打开的那批。
如果这批的期望是负的，说明 A 引擎的 alpha 全部锁在买不到的那一侧。
"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
COLS = ["symbol", "date", "open", "high", "low", "close", "pc", "ret", "lim_px",
        "zt", "streak", "amt20", "vr", "open_gap", "yizi", "n_open", "n_close"]
df = pq.read_table(P, columns=COLS).to_pandas()
df["date"] = pd.to_datetime(df["date"])
df["year"] = df["date"].dt.year
df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
df["streak_prev"] = df.groupby("symbol")["streak"].shift(1).fillna(0)

COST = 0.0013
base = (df["pc"] >= 2.0) & (df["amt20"] >= 2e7) & df["n_open"].notna()
df["net"] = df["n_open"] / df["close"] - 1.0 - COST      # 收盘买、次日开盘卖
NDAYS = df["date"].nunique()


def rep(mask, label):
    s = df.loc[mask, "net"].dropna()
    if len(s) < 40:
        print("%-44s n=%-5d 样本不足" % (label, len(s)))
        return
    t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    print("%-44s n=%-5d 笔/日%5.1f %+7.3f%% t=%6.2f 胜率 %5.1f%%"
          % (label, len(s), len(s) / NDAYS, s.mean() * 100, t, (s > 0).mean() * 100))


touched_up = base & (~df["yizi"]) & (df["high"] >= df["lim_px"] - 1e-6)
broke = touched_up & (~df["zt"])          # 盘中触板但收盘没封住

print("=" * 104)
print("【1】能在收盘买到的样本：盘中触板、收盘未封（炸板）")
print("=" * 104)
rep(broke, "全部炸板 收盘买→次日开盘卖")
print("\n  按当日跌幅分层（收盘相对涨停价的深度）：")
depth = df["close"] / df["lim_px"] - 1.0
for lo, hi in [(-0.12, -0.07), (-0.07, -0.045), (-0.045, -0.025), (-0.025, -0.005)]:
    rep(broke & (depth >= lo) & (depth < hi), "  收盘低于涨停 %.1f%%~%.1f%%" % (lo * 100, hi * 100))

print("\n  按昨日连板数：")
for k in [0, 1, 2, 3]:
    rep(broke & (df["streak_prev"] == k).values, "  昨 %d 板→今日炸板" % k)

print("\n  炸板 + 缩量（vr<=2，全天口径，仅作参考）：")
rep(broke & (df["vr"] <= 2.0), "  vr<=2")
rep(broke & (df["vr"] > 4.0), "  vr>4")

print("\n" + "=" * 104)
print("【2】对照：同样收盘买，但买的是封住的（买不到，仅作上界对照）")
print("=" * 104)
rep(base & df["zt"] & df["streak"].isin([2, 3]), "2-3板封住 收盘买（不可成交）")

print("\n" + "=" * 104)
print("【3】另一条买得到的路：昨日涨停、今日低开，开盘买")
print("=" * 104)
prev_zt = df.groupby("symbol")["zt"].shift(1).fillna(False)
df["net_open"] = df["n_open"] / df["open"] - 1.0 - COST
sub = df.loc[base & prev_zt & (df["open_gap"] <= -0.02)]
s = sub["net_open"].dropna()
if len(s) > 40:
    t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    print("昨涨停今低开>2%% 开盘买→次日开盘卖   n=%-5d %+7.3f%% t=%6.2f 胜率 %5.1f%%"
          % (len(s), s.mean() * 100, t, (s > 0).mean() * 100))

print("\n" + "=" * 104)
print("【4】S4 的真实可执行面：昨日炸板、今日盘中再触板")
print("=" * 104)
prev_broke = (df.groupby("symbol")["high"].shift(1) >= df.groupby("symbol")["lim_px"].shift(1) - 1e-6) & \
             (~df.groupby("symbol")["zt"].shift(1).fillna(False))
s4_touch = base & prev_broke.fillna(False) & (df["high"] >= df["lim_px"] - 1e-6) & (~df["yizi"])
df["net_lim"] = df["n_open"] / df["lim_px"] - 1.0 - COST
print("   昨日炸板→今日触板的样本 %d 笔（占昨日炸板 %.1f%%）"
      % (s4_touch.sum(), s4_touch.sum() / max(prev_broke.fillna(False).sum(), 1) * 100))
s = df.loc[s4_touch, "net_lim"].dropna()
if len(s) > 40:
    t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    print("   S4 按涨停价成交  n=%-5d %+7.3f%% t=%6.2f 胜率 %5.1f%%"
          % (len(s), s.mean() * 100, t, (s > 0).mean() * 100))
s = df.loc[s4_touch, "net"].dropna()
t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
print("   S4 按收盘价成交  n=%-5d %+7.3f%% t=%6.2f 胜率 %5.1f%%"
      % (len(s), s.mean() * 100, t, (s > 0).mean() * 100))
