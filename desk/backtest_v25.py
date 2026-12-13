# coding=utf-8
"""第十五轮：把上面那个"核心+卫星"落到能真跑的口径上。

上一轮（v24）用的是"每天把两条腿拉回固定比例"，这在实盘做不到，而且
等于免费再平衡，会把夏普抬高。这里改成：

  每月第一个交易日定一次比例，月内让它自己漂；
  每次再平衡按漂移量收 0.12% 的单边成本。

同时把 2024-01 之后单独切出来做样本外，防止"好看只是这一段"。
"""
import json
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS

BASE = os.path.dirname(os.path.abspath(__file__))
COST = 0.0012
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80)


def blend_monthly(core_ret, sat_ret, core_w, cost=COST):
    """月初定权重、月内自由漂移；仅月末把两条腿拉回目标，并对漂移额收成本。"""
    rets = []
    wc, ws = core_w, 1.0 - core_w
    last_month = None
    for dt, rc, rs in zip(core_ret.index, core_ret.values, sat_ret.values):
        m = (dt.year, dt.month)
        fee = 0.0
        if m != last_month:
            total = wc + ws
            fee = abs(wc / total - core_w) * cost      # 再平衡的换手成本
            wc, ws = core_w, 1.0 - core_w
            last_month = m
        p = wc * rc + ws * rs
        wc *= (1 + rc)
        ws *= (1 + rs)
        rets.append(p - fee)
    return pd.Series(rets, index=core_ret.index)


def stats(ret):
    nav = (1 + ret).cumprod()
    n = len(ret) / 252.0
    cagr = nav.iloc[-1] ** (1 / n) - 1
    mdd = (nav / nav.cummax() - 1).min()
    sharpe = ret.mean() / ret.std() * np.sqrt(252) if ret.std() > 0 else 0
    return dict(cagr=float(cagr), mdd=float(mdd), sharpe=float(sharpe),
                calmar=float(cagr / abs(mdd)) if mdd < 0 else 0)


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    core_pool = [s for s, _ in POOL[:15] if s in panel.columns]
    v11 = run2(panel, core_pool, **dict(LIVE, target_vol=0.22))["_ret"]
    static = panel[["SHSE.512890", "SHSE.511260"]].dropna()
    r_static = (static["SHSE.512890"].pct_change().fillna(0) * 0.7 +
                static["SHSE.511260"].pct_change().fillna(0) * 0.3)
    common = v11.index.intersection(r_static.index)
    v11, r_static = v11.loc[common], r_static.loc[common]

    print("%-12s %24s %24s" % ("核心/卫星", "全期 年化/回撤/夏普", "2024起 年化/回撤/夏普"))
    print("-" * 64)
    rows = []
    for core_w in (1.0, 0.8, 0.7, 0.6, 0.5, 0.4, 0.0):
        ret = blend_monthly(r_static, v11, core_w)
        a = stats(ret)
        b = stats(ret.loc["2024-01-01":])
        print("%-12s %6.1f%%/%6.1f%%/%5.2f      %6.1f%%/%6.1f%%/%5.2f" % (
            "%.0f/%.0f" % (core_w * 100, (1 - core_w) * 100),
            a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))
        y = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
        rows.append({"core": core_w, "all": a, "oos": b,
                     "yearly": {str(i): float(v) for i, v in y.items()}})

    print("\n==== 逐年（月度再平衡+成本）====")
    yy = [i for i in range(2019, 2027)]
    print("%-10s" % "核心/卫星" + "".join("%6d" % i for i in yy))
    for row in rows:
        s = row["yearly"]
        print("%-10s" % ("%.0f/%.0f" % (row["core"] * 100, (1 - row["core"]) * 100)) +
              "".join("%5.0f%%" % (s[str(i)] * 100) if str(i) in s else "     -" for i in yy))

    with open(os.path.join(BASE, "backtest_v25.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v25.json")


if __name__ == "__main__":
    main()
