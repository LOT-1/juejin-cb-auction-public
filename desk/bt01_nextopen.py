# -*- coding: utf-8 -*-
"""01 最后一条路：次日开盘进场（永远能成交），再决定何时出。

如果连这条路都是负的，01 的打板体系在仿真里就没有可执行的正期望。
"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
COLS = ["symbol", "date", "open", "high", "low", "close", "pc", "ret", "lim_px",
        "zt", "streak", "amt20", "vr", "open_gap", "yizi", "n_open", "n_high", "n_close"]
df = pq.read_table(P, columns=COLS).to_pandas()
df["date"] = pd.to_datetime(df["date"])
df["year"] = df["date"].dt.year
df = df.sort_values(["symbol", "date"]).reset_index(drop=True)

COST = 0.0013
base = (df["pc"] >= 2.0) & (df["amt20"] >= 2e7) & df["n_open"].notna() & df["n_close"].notna()
sealed23 = base & df["zt"] & df["streak"].isin([2, 3]) & (~df["yizi"])
NDAYS = df["date"].nunique()

# 次日开盘买：以 n_open 为买入成本，n_close 为当日收盘
df["r_oc"] = df["n_close"] / df["n_open"] - 1.0 - COST
df["r_oh"] = df["n_high"] / df["n_open"] - 1.0 - COST


def rep(mask, col, label):
    s = df.loc[mask, col].dropna()
    if len(s) < 40:
        print("%-50s n=%-5d 样本不足" % (label, len(s)))
        return
    t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    print("%-50s n=%-5d 笔/日%5.1f %+7.3f%% t=%6.2f 胜率 %5.1f%%"
          % (label, len(s), len(s) / NDAYS, s.mean() * 100, t, (s > 0).mean() * 100))


print("=" * 106)
print("【1】2-3 板封住 → 次日开盘买（一定成交），当日收盘卖")
print("=" * 106)
rep(sealed23, "r_oc", "次日开盘买 → 当日收盘卖")
rep(sealed23, "r_oh", "次日开盘买 → 当日最高卖（不可实现，仅上界）")

print("\n  按次日开盘跳空分层（这个开盘时就看得见）：")
for lo, hi in [(-1, -0.05), (-0.05, -0.02), (-0.02, 0), (0, 0.02), (0.02, 0.05), (0.05, 1)]:
    m = sealed23 & (df["n_open"] / df["close"] - 1.0 >= lo) & (df["n_open"] / df["close"] - 1.0 < hi)
    rep(m, "r_oc", "  次日开盘 %+.0f%%~%+.0f%%" % (lo * 100, hi * 100))

print("\n  按连板数：")
for k in [2, 3]:
    rep(sealed23 & (df["streak"] == k), "r_oc", "  %d 板" % k)

print("\n" + "=" * 106)
print("【2】同一条路，但只在'低开'时买（低开才有反抽空间）")
print("=" * 106)
gapn = df["n_open"] / df["close"] - 1.0
for lo in [-0.09, -0.06, -0.04, -0.02, 0.0]:
    rep(sealed23 & (gapn <= lo) & (gapn >= -0.12), "r_oc",
        "  次日开盘 <= %+.0f%%" % (lo * 100))

print("\n" + "=" * 106)
print("【3】首板封住 → 次日开盘买（样本更大）")
print("=" * 106)
sealed1 = base & df["zt"] & (df["streak"] == 1) & (~df["yizi"])
rep(sealed1, "r_oc", "首板封住 → 次日开盘买、收盘卖")
rep(sealed1 & (gapn <= -0.02), "r_oc", "首板封住 + 次日低开2%")

print("\n" + "=" * 106)
print("【4】逐年（2-3板 → 次日开盘买、收盘卖）")
print("=" * 106)
sub = df.loc[sealed23].dropna(subset=["r_oc"])
for y, g in sub.groupby("year")["r_oc"]:
    if len(g) > 30:
        print("   %d  n=%-5d %+7.3f%%  t=%6.2f 胜率 %5.1f%%"
              % (y, len(g), g.mean() * 100,
                 g.mean() / (g.std(ddof=1) / np.sqrt(len(g))), (g > 0).mean() * 100))
