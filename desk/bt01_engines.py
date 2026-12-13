# -*- coding: utf-8 -*-
"""01 进攻盘：把三个引擎的结论在面板上逐笔重算。

口径与 v78 文档一致：收盘买（封板价）、次日开盘卖、13bp 往返成本、
剔除一字板 / <2 元 / 20 日成交额<2000 万。
"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

P = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\panel_01.parquet"
COLS = ["symbol", "date", "open", "high", "low", "close", "pc", "ret", "lim_px",
        "zt", "streak", "amt20", "vr", "open_gap", "opened", "yizi",
        "n_open", "n_high", "n_low", "n_close", "mkt_next", "amount"]
df = pq.read_table(P, columns=COLS).to_pandas()
df["date"] = pd.to_datetime(df["date"])
df["year"] = df["date"].dt.year
df = df.sort_values(["symbol", "date"]).reset_index(drop=True)

COST = 0.0013
BASE = (df["pc"] >= 2.0) & (df["amt20"] >= 2e7) & (~df["yizi"]) & df["n_open"].notna()
df["ng"] = df["n_open"] / df["close"] - 1.0          # 次日开盘卖
df["nh"] = df["n_high"] / df["close"] - 1.0
df["nc"] = df["n_close"] / df["close"] - 1.0


def stat(mask, label, retcol="ng"):
    s = df.loc[mask, retcol].dropna()
    if len(s) == 0:
        print("%-26s 无样本" % label)
        return None
    net = s - COST
    t = net.mean() / (net.std(ddof=1) / np.sqrt(len(net))) if len(net) > 1 else 0.0
    print("%-26s n=%-6d 均值 %+7.3f%%  t=%6.2f  胜率 %5.1f%%  中位 %+6.3f%%"
          % (label, len(net), net.mean() * 100, t, (net > 0).mean() * 100,
             net.median() * 100))
    return net


print("=" * 92)
print("【1】A 主引擎：2-3 板封住，收盘买，次日开盘卖")
print("=" * 92)
a = BASE & df["zt"] & df["streak"].isin([2, 3])
net_a = stat(a, "A 2-3板（文档称 +3.17%）")
print("\n   逐年：")
for y, g in df.loc[a].groupby("year")["ng"]:
    g = g.dropna() - COST
    if len(g):
        print("     %d  n=%-5d %+7.3f%%  t=%5.2f" % (y, len(g), g.mean() * 100,
                                                     g.mean() / (g.std(ddof=1) / np.sqrt(len(g)))))

print("\n   streak 细分（含 1 板与 4+ 板作对照）：")
for k in [1, 2, 3, 4, 5]:
    m = BASE & df["zt"] & (df["streak"] == k)
    stat(m, "  %d 板" % k)

print("\n   出场方式对照（A 2-3板，同一批样本）：")
for col, nm in [("ng", "次日开盘"), ("nh", "次日最高"), ("nc", "次日收盘")]:
    stat(a, "  出:" + nm, col)

print("\n   20cm/30cm（创业/科创/北交）剔除前后：")
m20 = df["symbol"].str.startswith(("SZSE.30", "SHSE.68", "BJSE"))
stat(a & ~m20, "  仅 10cm 主板")
stat(a & m20, "  仅 20/30cm")

print("\n" + "=" * 92)
print("【2】S4 弱转强：昨日炸板、今日封住（文档称 2382 笔 +1.42%）")
print("=" * 92)
df["opened_prev"] = df.groupby("symbol")["opened"].shift(1)
s4 = BASE & df["zt"] & df["opened_prev"].fillna(False)
stat(s4, "S4 弱转强")

print("\n" + "=" * 92)
print("【3】S5 龙头首阴（文档称 338 笔 -2.55%，已关）")
print("=" * 92)
prev_zt = df.groupby("symbol")["zt"].shift(1)
prev_streak = df.groupby("symbol")["streak"].shift(1)
s5 = (BASE & prev_zt.fillna(False) & (prev_streak >= 3) &
      (df["ret"] <= 0) & (df["ret"] >= -0.05) & (df["amount"] >= 5e7) &
      (df["low"] >= df["pc"] * 0.94))
stat(s5, "S5 首阴（按次日开盘）")

print("\n" + "=" * 92)
print("【4】炸板日的真实代价：2-3板盘中触板但收盘没封住")
print("=" * 92)
touch = BASE & (df["streak"] >= 1) & (df["high"] >= df["lim_px"] - 1e-6) & (~df["zt"])
stat(touch, "触板未封（按次日开盘）")
print("   注：若在涨停价被成交、当日炸板，当日浮亏 = close/lim_px-1")

print("\n" + "=" * 92)
print("【5】A 引擎的可加过滤项（在 2-3板样本内做分层）")
print("=" * 92)
sub = df.loc[a].copy()
sub["net"] = sub["ng"] - COST
for col, q in [("amt20", [0, .5, .8, .95, 1]), ("vr", [0, .3, .7, .9, 1]),
               ("open_gap", [0, .3, .7, .9, 1])]:
    v = sub[col].dropna()
    if len(v) < 100:
        continue
    qs = v.quantile(q).values
    print("\n   按 %s 分层（分位点 %s）：" % (col, np.round(qs, 3)))
    for i in range(4):
        lo, hi = qs[i], qs[i + 1]
        m = (sub[col] >= lo) & (sub[col] <= hi)
        g = sub.loc[m, "net"].dropna()
        if len(g) > 30:
            print("      [%8.3f, %8.3f]  n=%-5d %+7.3f%%  t=%5.2f"
                  % (lo, hi, len(g), g.mean() * 100,
                     g.mean() / (g.std(ddof=1) / np.sqrt(len(g)))))
