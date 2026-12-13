# -*- coding: utf-8 -*-
"""决定性检验：分钟 bar 的 o 到底是集合竞价价，还是连续竞价第一笔？

方法：对每个券·日，取 tick 里 09:25:00~09:30:00 之间的最后一笔（竞价撮合结果），
      与分钟 bar(931) 的 o 比对。
如果两者几乎相等，则 o = 竞价价，回测的"按开盘价进场"只有参加集合竞价才成立。
"""
import os
import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
TICK = os.path.join(BASE, r"tick\cb_tick_5d.parquet")
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

t = pd.read_parquet(TICK, columns=["sym", "ts", "px", "ap0", "bp0"])
t["sym2"] = t["sym"].str.replace(".", "_", regex=False)
t["d"] = pd.to_datetime(t["ts"].dt.date)
t["hms"] = t["ts"].dt.hour * 3600 + t["ts"].dt.minute * 60 + t["ts"].dt.second
t = t[t["px"] > 0].sort_values(["sym2", "d", "ts"])

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
mo = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "m_open"})

rows = []
for (s, d), gg in t.groupby(["sym2", "d"]):
    auc = gg[(gg["hms"] >= 9 * 3600 + 20 * 60) & (gg["hms"] < 9 * 3600 + 30 * 60)]
    c0 = gg[gg["hms"] >= 9 * 3600 + 30 * 60]
    rows.append((s, d,
                 auc["px"].iloc[-1] if len(auc) else np.nan,
                 c0["px"].iloc[0] if len(c0) else np.nan,
                 len(auc)))
x = pd.DataFrame(rows, columns=["sym", "d", "p_auc", "p_c0", "n_auc"]).merge(mo, on=["sym", "d"], how="inner")
x = x.dropna(subset=["p_auc", "p_c0", "m_open"])
print("样本 {0} 个券·日".format(len(x)))
print("竞价区间(09:20-09:30) tick 笔数：中位 {0:.0f}  最少 {1}  最多 {2}"
      .format(x["n_auc"].median(), x["n_auc"].min(), x["n_auc"].max()))

for col, lab in [("p_auc", "竞价最后一笔"), ("p_c0", "09:30 后第一笔")]:
    diff = x[col] / x["m_open"] - 1.0
    print("{0:<16} vs 分钟o：均值 {1:6.1f}bp  中位 {2:6.1f}bp  |差|<3bp 占比 {3:5.1f}%"
          .format(lab, diff.mean() * 1e4, diff.median() * 1e4,
                  float((diff.abs() < 0.0003).mean()) * 100))

print("\n结论判据：若「竞价最后一笔」与分钟 o 高度吻合，则 o 是竞价价。")
