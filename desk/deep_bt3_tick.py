# -*- coding: utf-8 -*-
"""用 5 日 tick 校准「开盘后第一分钟」到底能赚多少。

三个价格必须分清：
  P_auc  集合竞价成交价（09:25-09:30 撮合）
  P_t0   09:30:00 连续竞价第一笔
  P_buy  09:30:05 我们真正能买到的价（卖一）
"""
import os
import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = os.path.join(BASE, r"tick\cb_tick_5d.parquet")
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

t = pd.read_parquet(TICK)
t["sym2"] = t["sym"].str.replace(".", "_", regex=False)
t["d"] = pd.to_datetime(t["ts"].dt.date)
t["hms"] = t["ts"].dt.hour * 3600 + t["ts"].dt.minute * 60 + t["ts"].dt.second
t = t[t["px"] > 0].sort_values(["sym2", "d", "ts"])

# 分钟数据的日线
mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
first = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "m_open"})
cl = mn.groupby(["sym", "d"])["c"].last().rename("m_close").reset_index()
dly = first.merge(cl, on=["sym", "d"]).sort_values(["sym", "d"])
dly["prev"] = dly.groupby("sym")["m_close"].shift(1)
dly["gap"] = dly["m_open"] / dly["prev"] - 1.0
dly = dly.dropna(subset=["prev"])

rows = []
for (s, d), gg in t.groupby(["sym2", "d"]):
    g = gg[(gg["hms"] >= 9 * 3600 + 30 * 60) & (gg["hms"] <= 9 * 3600 + 32 * 60 + 30)]
    if g.empty:
        continue
    t0 = g.iloc[0]
    # 09:30:05 之后第一笔
    m5 = g[g["hms"] >= 9 * 3600 + 30 * 60 + 5]
    t5 = m5.iloc[0] if not m5.empty else t0
    m60 = g[g["hms"] >= 9 * 3600 + 31 * 60]
    t60 = m60.iloc[0] if not m60.empty else None
    rows.append((s, d, t0["px"], t0["ap0"], t5["px"], t5["ap0"],
                 (t60["px"] if t60 is not None else np.nan),
                 t0["ts"].time(), t5["ts"].time()))
tk = pd.DataFrame(rows, columns=["sym", "d", "p_t0", "ask_t0", "p_t5", "ask_t5", "p_t60", "ts0", "ts5"])

m = tk.merge(dly[["sym", "d", "m_open", "gap"]], on=["sym", "d"], how="left")
m = m.dropna(subset=["m_open"])
print("tick 覆盖 {0} 个券·日".format(len(m)))
print("tick 首笔时间分布：")
print(m["ts0"].astype(str).str[:5].value_counts().head(5).to_string())

m["auc_vs_minopen"] = m["p_t0"] / m["m_open"] - 1.0
print("\n[tick 09:30:00 首笔 vs 分钟bar开盘价]  均值 {0:.1f}bp  中位 {1:.1f}bp"
      .format(m["auc_vs_minopen"].mean() * 1e4, m["auc_vs_minopen"].median() * 1e4))
print("  两者相差 <5bp 的比例 {0:.1f}%".format(float((m["auc_vs_minopen"].abs() < 0.0005).mean()) * 100))

m["p_t5_vs_t0"] = m["p_t5"] / m["p_t0"] - 1.0
m["ask_t5_vs_t0"] = m["ask_t5"] / m["p_t0"] - 1.0
m["t60_vs_t5"] = m["p_t60"] / m["p_t5"] - 1.0
m["t60_vs_t0"] = m["p_t60"] / m["p_t0"] - 1.0

print("\n===== 全部 {0} 个券·日 =====".format(len(m)))
for col, lab in [("p_t5_vs_t0", "09:30:05 成交价 / 09:30:00"),
                 ("ask_t5_vs_t0", "09:30:05 卖一 / 09:30:00"),
                 ("t60_vs_t5", "09:31:00 / 09:30:05"),
                 ("t60_vs_t0", "09:31:00 / 09:30:00")]:
    print("  {0:<22} 均值 {1:6.1f}bp  中位 {2:6.1f}bp".format(
        lab, m[col].mean() * 1e4, m[col].median() * 1e4))

sel = m[(m["gap"] <= -0.004) & (m["gap"] >= -0.060)]
print("\n===== 跳空券（gap 在 -6%~-0.4%），{0} 个 =====".format(len(sel)))
if len(sel) > 5:
    for col, lab in [("p_t5_vs_t0", "09:30:05 成交价 / 09:30:00"),
                     ("ask_t5_vs_t0", "09:30:05 卖一 / 09:30:00"),
                     ("t60_vs_t5", "09:31:00 / 09:30:05"),
                     ("t60_vs_t0", "09:31:00 / 09:30:00")]:
        print("  {0:<22} 均值 {1:6.1f}bp  中位 {2:6.1f}bp".format(
            lab, sel[col].mean() * 1e4, sel[col].median() * 1e4))
    # 真实可做的：09:30:05 按卖一买入，09:31:00 按买一卖出
    sel2 = sel.copy()
    print("\n  按「09:30:05 卖一买 / 09:31:00 成交价卖」单笔净收益：")
    gross = sel2["t60_vs_t5"]
    print("    均值 {0:.1f}bp  中位 {1:.1f}bp  正收益占比 {2:.0f}%".format(
        gross.mean() * 1e4, gross.median() * 1e4, float((gross > 0).mean()) * 100))
else:
    print("  样本不足")
