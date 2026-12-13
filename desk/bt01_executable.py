# -*- coding: utf-8 -*-
"""01 A 引擎的可执行版本：在涨停价挂买单，能成交就成交。

这是全篇最关键的一张表：
  - 文档口径 = "封住之后"的条件收益（+2.71%），但那要求你在封板状态下买入；
  - 可执行口径 = 只要盘中触及涨停就按涨停价成交（挂单必然被砸中），
    盈亏按次日开盘相对"买入价=涨停价"算。
两者的差，就是"买得到"与"买得好"的差。
"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
COLS = ["symbol", "date", "open", "high", "low", "close", "pc", "ret", "lim_px",
        "zt", "streak", "amt20", "vr", "open_gap", "yizi", "n_open", "n_high"]
df = pq.read_table(P, columns=COLS).to_pandas()
df["date"] = pd.to_datetime(df["date"])
df["year"] = df["date"].dt.year
df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
df["streak_prev"] = df.groupby("symbol")["streak"].shift(1).fillna(0)

COST = 0.0013
base = (df["pc"] >= 2.0) & (df["amt20"] >= 2e7) & df["n_open"].notna() & df["lim_px"].notna()

# 候选：昨天已经是 1 板或 2 板 → 今天封住就是 2 板或 3 板
cand = base & df["streak_prev"].isin([1, 2]) & (~df["yizi"])
touch = cand & (df["high"] >= df["lim_px"] - 1e-6)

print("=" * 96)
print("【A】候选池：昨日 1-2 板（今日封住即为 2-3 板），盘中触及涨停")
print("=" * 96)
print("候选 %d 笔，其中触及涨停 %d 笔（%.1f%%）"
      % (cand.sum(), touch.sum(), touch.sum() / max(cand.sum(), 1) * 100))
sealed = touch & df["zt"]
broke = touch & (~df["zt"])
print("  封住 %d 笔（%.1f%%）  炸板 %d 笔（%.1f%%）"
      % (sealed.sum(), sealed.sum() / touch.sum() * 100,
         broke.sum(), broke.sum() / touch.sum() * 100))

print("\n" + "=" * 96)
print("【B】两种口径的期望（成本 13bp）")
print("=" * 96)


def rep(mask, buy_col, label):
    sub = df.loc[mask]
    buy = sub[buy_col]
    r = (sub["n_open"] / buy - 1.0).dropna() - COST
    if len(r) == 0:
        print("%-34s 无样本" % label)
        return
    t = r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))
    print("%-34s n=%-6d %+7.3f%%  t=%6.2f  胜率 %5.1f%%"
          % (label, len(r), r.mean() * 100, t, (r > 0).mean() * 100))


# 口径1：文档的"封住后按收盘价买"
rep(sealed, "close", "① 只算封住的（按收盘价买）＝文档口径")
# 口径2：可执行——触及即按涨停价成交，全部计入
rep(touch, "lim_px", "② 触及即成交（买价=涨停价）＝可执行")
# 口径3：同上但只在炸板时成交（逆向选择最坏情形）
rep(broke, "lim_px", "③ 只在炸板时成交（最坏逆向选择）")

print("\n   拆分：封住那批按涨停价买 vs 炸板那批按涨停价买")
rep(sealed, "lim_px", "   封住批（买价=涨停价）")
rep(broke, "lim_px", "   炸板批（买价=涨停价）")

print("\n" + "=" * 96)
print("【C】口径②逐年（这是可执行版本的真实曲线）")
print("=" * 96)
sub = df.loc[touch].copy()
sub["net"] = sub["n_open"] / sub["lim_px"] - 1.0 - COST
for y, g in sub.groupby("year")["net"]:
    g = g.dropna()
    if len(g) > 20:
        print("   %d  n=%-5d %+7.3f%%  t=%6.2f  胜率 %5.1f%%"
              % (y, len(g), g.mean() * 100,
                 g.mean() / (g.std(ddof=1) / np.sqrt(len(g))), (g > 0).mean() * 100))

print("\n" + "=" * 96)
print("【D】能不能用「封单质量」把炸板那批提前剔掉？——分层检验")
print("=" * 96)
sub = df.loc[touch].copy()
sub["net"] = sub["n_open"] / sub["lim_px"] - 1.0 - COST
sub["sealed"] = sub["zt"]
print("可用的、下单前就能看到的字段：昨日连板数、20日成交额、量比、开盘跳空")
for col in ["streak_prev", "vr", "open_gap"]:
    v = sub[col].dropna()
    if col == "streak_prev":
        grp = sub.groupby("streak_prev")["net"]
        for k, g in grp:
            g = g.dropna()
            if len(g) > 50:
                print("   streak_prev=%d  n=%-5d %+7.3f%%  封住率 %.1f%%"
                      % (k, len(g), g.mean() * 100,
                         sub.loc[(sub["streak_prev"] == k), "sealed"].mean() * 100))
    else:
        qs = v.quantile([0, .25, .5, .75, 1]).values
        for i in range(4):
            m = (sub[col] >= qs[i]) & (sub[col] <= qs[i + 1])
            g = sub.loc[m, "net"].dropna()
            if len(g) > 50:
                print("   %s [%7.3f,%7.3f]  n=%-5d %+7.3f%%  封住率 %.1f%%"
                      % (col, qs[i], qs[i + 1], len(g), g.mean() * 100,
                         sub.loc[m, "sealed"].mean() * 100))
