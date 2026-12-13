# -*- coding: utf-8 -*-
"""诊断面板字段：lim_px / opened / yizi 的真实含义，以及"买不到"的量化。"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
COLS = ["symbol", "date", "open", "high", "low", "close", "pc", "ret", "lim_px",
        "zt", "streak", "amt20", "vr", "open_gap", "opened", "yizi", "n_open"]
df = pq.read_table(P, columns=COLS).to_pandas()
df["date"] = pd.to_datetime(df["date"])

print("=== lim_px 覆盖率 ===")
print("全样本 lim_px 非空 %.2f%%" % (df["lim_px"].notna().mean() * 100))
print(df.groupby("zt")["lim_px"].apply(lambda s: s.notna().mean() * 100)
      .rename("lim_px非空%").to_string())

print("\n=== opened 与 zt 的交叉表 ===")
print(pd.crosstab(df["zt"], df["opened"], margins=True).to_string())

print("\n=== yizi 与 zt ===")
print(pd.crosstab(df["zt"], df["yizi"]).to_string())

z = df["zt"]
print("\n=== 涨停收盘时，close 与 lim_px 的偏差 ===")
d = (df.loc[z, "close"] / df.loc[z, "lim_px"] - 1.0).dropna()
print("样本 %d  均值 %.5f%%  中位 %.5f%%  |x|>1bp 占比 %.2f%%"
      % (len(d), d.mean() * 100, d.median() * 100, (d.abs() > 1e-4).mean() * 100))

print("\n=== 非涨停但盘中触及涨停（炸板），close 相对 lim_px ===")
touch = (~z) & (df["high"] >= df["lim_px"] - 1e-6) & df["lim_px"].notna()
print("样本 %d" % touch.sum())
if touch.sum():
    dd = (df.loc[touch, "close"] / df.loc[touch, "lim_px"] - 1.0).dropna()
    print("收盘相对涨停价：均值 %.3f%%  中位 %.3f%%  分位 %s"
          % (dd.mean() * 100, dd.median() * 100,
             np.round(dd.quantile([.1, .25, .5, .75, .9]).values * 100, 2)))

print("\n=== 2-3 板里，盘中开板过的比例 ===")
base = (df["pc"] >= 2.0) & (df["amt20"] >= 2e7) & (~df["yizi"])
a23 = base & z & df["streak"].isin([2, 3])
print("2-3板封住（收盘） %d 笔" % a23.sum())
print("其中 opened=True 占 %.1f%%" % (df.loc[a23, "opened"].mean() * 100))

print("\n=== 关键：如果只在'盘中开板'时才能成交，条件收益是多少 ===")
print("（用 close/lim_px 当日浮亏 + 次日开盘相对涨停价 来估）")
fill = a23 & df["opened"]
sub = df.loc[fill].copy()
if len(sub):
    same_day = sub["close"] / sub["lim_px"] - 1.0
    nxt = sub["n_open"] / sub["lim_px"] - 1.0
    print("开板过 %d 笔：当日收盘相对买入价 均值 %.3f%% 中位 %.3f%%"
          % (len(sub), same_day.mean() * 100, same_day.median() * 100))
    print("             次日开盘相对买入价 均值 %.3f%% 中位 %.3f%%"
          % (nxt.mean() * 100, nxt.median() * 100))
    print("             次日开盘为正的比例 %.1f%%" % ((nxt > 0).mean() * 100))
