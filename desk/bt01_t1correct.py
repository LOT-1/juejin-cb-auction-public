# -*- coding: utf-8 -*-
"""纠正：A 股 T+1，当日买不能当日卖。

合规口径 = 第 T+1 日开盘买、第 T+2 日开盘卖（持有 1 个交易日）。
前面"开盘买当日收盘卖"的结果作废，不能用。
"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
COLS = ["symbol", "date", "open", "close", "pc", "lim_px", "zt", "streak",
        "amt20", "vr", "yizi", "n_open"]
df = pq.read_table(P, columns=COLS).to_pandas()
df["date"] = pd.to_datetime(df["date"])
df = df.sort_values(["symbol", "date"]).reset_index(drop=True)

# 构造 T+1 开盘 与 T+2 开盘
df["o1"] = df["n_open"]                                   # 次日开盘
df["o2"] = df.groupby("symbol")["n_open"].shift(-1)       # 再次日开盘
df["c1"] = df.groupby("symbol")["close"].shift(-1)        # 次日收盘（作对照）

COST = 0.0013
base = (df["pc"] >= 2.0) & (df["amt20"] >= 2e7) & df["o1"].notna() & df["o2"].notna()
sealed23 = base & df["zt"] & df["streak"].isin([2, 3]) & (~df["yizi"])
sealed1 = base & df["zt"] & (df["streak"] == 1) & (~df["yizi"])

df["r11"] = df["o2"] / df["o1"] - 1.0 - COST        # T+1 开盘买、T+2 开盘卖（合规）
df["r1c"] = df["c1"] / df["o1"] - 1.0 - COST        # T+1 开盘买、T+1 收盘卖（违规，仅对照）
gap = df["o1"] / df["close"] - 1.0                   # 次日开盘跳空，开盘时可见


def rep(mask, col, label):
    s = df.loc[mask, col].dropna()
    if len(s) < 40:
        print("%-46s n=%-5d 样本不足" % (label, len(s)))
        return
    t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    print("%-46s n=%-5d %+7.3f%% t=%6.2f 胜率 %5.1f%%"
          % (label, len(s), s.mean() * 100, t, (s > 0).mean() * 100))


print("=" * 100)
print("【合规】2-3 板封住 → 次日开盘买 → 再次日开盘卖")
print("=" * 100)
rep(sealed23, "r11", "全样本")
print("\n  按次日开盘跳空分层（09:30 可见）：")
for lo, hi in [(-1, -0.05), (-0.05, -0.02), (-0.02, 0), (0, 0.02), (0.02, 0.05), (0.05, 1)]:
    rep(sealed23 & (gap >= lo) & (gap < hi), "r11", "  开盘 %+.0f%%~%+.0f%%" % (lo * 100, hi * 100))
print("\n  只看低开（<=-2%%，可直接挂单）：")
rep(sealed23 & (gap <= -0.02), "r11", "  2-3板 + 次日低开2%%")
rep(sealed1 & (gap <= -0.02), "r11", "  首板  + 次日低开2%%")
rep(sealed1 & (gap <= -0.04), "r11", "  首板  + 次日低开4%%")

print("\n  对照（违规口径，仅用于说明差异）：")
rep(sealed23 & (gap <= -0.02), "r1c", "  2-3板低开2%% 当日收盘卖（T+1 违规）")

print("\n" + "=" * 100)
print("【逐年】2-3板 + 次日低开2%，合规持有 1 日")
print("=" * 100)
m = sealed23 & (gap <= -0.02)
sub = df.loc[m].dropna(subset=["r11"])
sub = sub.assign(year=sub["date"].dt.year)
for y, g in sub.groupby("year")["r11"]:
    if len(g) > 20:
        print("   %d  n=%-4d %+7.3f%%  t=%6.2f 胜率 %5.1f%%"
              % (y, len(g), g.mean() * 100,
                 g.mean() / (g.std(ddof=1) / np.sqrt(len(g))), (g > 0).mean() * 100))
print("\n   日均笔数 %.2f" % (len(sub) / df["date"].nunique()))
