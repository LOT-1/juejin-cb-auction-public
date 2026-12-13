# -*- coding: utf-8 -*-
"""第二十四轮：黄金腿加 200 日线过滤后，重新定两个账户的配比。"""
import os

import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE
from backtest_v34 import core_variant

BASE = os.path.dirname(os.path.abspath(__file__))
POOL14 = [s for s, _ in POOL[:15] if s != "SHSE.518880"]


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s in POOL14 if s in panel.columns]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)
    sat = run2(panel, pool, **dict(LIVE))["_ret"]

    core_new = core_variant(r_div, r_bond, r_gold, (0.60, 0.25, 0.15), 200, 1.0)
    core_old = core_variant(r_div, r_bond, r_gold, (0.60, 0.25, 0.15))

    print("==== 新核心（黄金 200 日线过滤）的有效前沿 ====")
    print("%-10s %20s %20s" % ("核心/卫星", "全期", "2024 起"))
    rows = []
    for cw in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7):
        r = blend_multi([core_new, sat], (cw, 1 - cw))
        a, b = stats(r), stats(r.loc["2024-01-01":])
        print("%-10s %5.1f%%/%5.1f%%/%5.2f   %5.1f%%/%5.1f%%/%5.2f" % (
            "%.0f/%.0f" % (cw * 100, (1 - cw) * 100),
            a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))
        rows.append(dict(core=cw, all=a, oos=b))

    print("\n==== 新旧核心对照（两个账户）====")
    print("%-8s %-14s %18s %18s" % ("账户", "核心", "全期", "2024 起"))
    for cw, name in ((0.2, "**ST"), (0.6, "***ST")):
        for lab, core in (("旧（无过滤）", core_old), ("新（200日线）", core_new)):
            r = blend_multi([core, sat], (cw, 1 - cw))
            a, b = stats(r), stats(r.loc["2024-01-01":])
            print("%-8s %-14s %5.1f%%/%5.1f%%/%5.2f  %5.1f%%/%5.1f%%/%5.2f" % (
                name, lab, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
                b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 新核心的逐年 ====")
    y = core_new.groupby(core_new.index.year).apply(lambda x: (1 + x).prod() - 1)
    y0 = core_old.groupby(core_old.index.year).apply(lambda x: (1 + x).prod() - 1)
    print("%-6s %10s %10s" % ("年", "旧", "新"))
    for i in y.index:
        print("%-6d %9.1f%% %9.1f%%" % (i, y0.get(i, 0) * 100, y[i] * 100))

    print("\n==== 黄金过滤的开关次数（MA200，日频）====")
    p = (1 + r_gold).cumprod()
    on = (p > p.rolling(200).mean()).astype(int)
    print("切换 %d 次，持有黄金时间占比 %.0f%%" % (
        int((on.diff().abs() > 0).sum()), on.mean() * 100))


if __name__ == "__main__":
    main()
