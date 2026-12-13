# -*- coding: utf-8 -*-
"""A 段「按真实成交口径」复核：买入吃卖一（+9.8bp）、卖出砸买一（-9.8bp）。

原回测口径：开盘价买入、11:24 收盘价卖出、扣 1bp 佣金 + 10bp 滑点。
实测（1,399,847 条五档快照）：09:30 卖一相对现价中位 +9.8bp，成交价就是卖一，
所以单边成本不是 5bp 而是约 9.8bp。这里把这一层补上，看 edge 还剩多少。
"""
import os

import numpy as np
import pandas as pd

BASE = r"C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade"
MINU = os.path.join(BASE, r"hf\cb_min_all.parquet")

GAP_HI, GAP_LO = -0.006, -0.060
RET1_FLOOR = -0.05
TOPN = 30
SPREAD = 0.00098      # 实测卖一溢价中位 9.8bp
FEE = 0.00005         # 万0.5 单边
EXIT_HM = 1124

mn = pd.read_parquet(MINU, columns=["sym", "date", "mi", "hhmm", "o", "c"])
mn["d"] = pd.to_datetime(mn["date"])
mn = mn.sort_values(["sym", "d", "mi"])

# 每日开盘（mi=1 的 o 即 09:30 开盘价）与收盘
op = mn[mn["mi"] == 1][["sym", "d", "o"]].rename(columns={"o": "open"})
cl = (mn.groupby(["sym", "d"])["c"].last().reset_index().rename(columns={"c": "close"}))
x = mn[mn["hhmm"] == EXIT_HM][["sym", "d", "c"]].rename(columns={"c": "px_exit"})

day = op.merge(cl, on=["sym", "d"]).merge(x, on=["sym", "d"])
day = day.sort_values(["sym", "d"]).copy()
g = day.groupby("sym")
day["prev_close"] = g["close"].shift(1)
day["prev_prev"] = g["close"].shift(2)
day = day.dropna(subset=["prev_close", "prev_prev", "px_exit"])
day["gap"] = day["open"] / day["prev_close"] - 1.0
day["prev_ret"] = day["prev_close"] / day["prev_prev"] - 1.0
day["dow"] = day["d"].dt.weekday
day = day[day["dow"] < 5]

sel = day[(day["gap"] <= GAP_HI) & (day["gap"] >= GAP_LO)
          & (day["prev_ret"] >= RET1_FLOOR)].copy()


def run(with_spread):
    rows = []
    for d, gg in sel.groupby("d"):
        gg = gg.sort_values("gap").head(TOPN)
        buy = gg["open"] * (1 + SPREAD if with_spread else 1.0)
        sell = gg["px_exit"] * (1 - SPREAD if with_spread else 1.0)
        r = sell / buy - 1.0 - 2 * FEE
        rows.append({"d": d, "n": len(gg), "ret": r.mean()})
    eq = pd.DataFrame(rows).sort_values("d")
    eq["cum"] = (1 + eq["ret"]).cumprod()
    peak = eq["cum"].cummax()
    dd = (eq["cum"] / peak - 1).min()
    mean_bp = eq["ret"].mean() * 1e4
    t = eq["ret"].mean() / eq["ret"].std() * np.sqrt(len(eq))
    ann = eq["cum"].iloc[-1] ** (244 / len(eq)) - 1
    return eq, mean_bp, t, ann, dd


print("样本区间: %s ~ %s，标的 %d 只，交易日 %d 天" % (
    sel["d"].min().date(), sel["d"].max().date(),
    sel["sym"].nunique(), sel["d"].nunique()))

for tag, ws in [("旧口径（按开盘价成交，仅 10bp 滑点）", False),
                ("真实口径（吃卖一 / 砸买一，单边 9.8bp）", True)]:
    eq, mean_bp, t, ann, dd = run(ws)
    print("\n---- %s ----" % tag)
    print("日均选券 %.1f 只，日均收益 %+.2fbp（%.3f%%）" % (
        eq["n"].mean(), mean_bp, mean_bp / 100))
    print("t = %.2f，年化 %+.1f%%，最大回撤 %.2f%%" % (t, ann * 100, dd * 100))
    print("逐月: " + " ".join(
        "%s %+.1f%%" % (k, v * 100) for k, v in
        eq.set_index("d")["ret"].resample("M").apply(
            lambda s: (1 + s).prod() - 1).items()))

eq_f, *_ = run(True)
eq_n, *_ = run(False)
print("\n价差这一层吞掉的年化: %+.1f%% -> %+.1f%%" % (
    (eq_n["cum"].iloc[-1] ** (244 / len(eq_n)) - 1) * 100,
    (eq_f["cum"].iloc[-1] ** (244 / len(eq_f)) - 1) * 100))
print("逐日相关性 %.3f，说明只是成本平移，不是抽掉了 alpha" % (
    eq_f["ret"].corr(eq_n["ret"])))
