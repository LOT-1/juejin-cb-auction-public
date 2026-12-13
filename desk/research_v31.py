# -*- coding: utf-8 -*-
"""第二十一轮：黄金腿的优势是不是只来自 2025 一年？

这一步是自我审查。上一轮我据"掺金 15% 把核心从 10.3% 提到 11.1%"改了账户，
但黄金 2025 年涨 56.9%、2026 年跌 20.1%。如果把 2025 抽掉，这个结论还成立吗？
"""
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)

    variants = [("红利70/国债30", (0.70, 0.30, 0.00)),
                ("红利65/国债35", (0.65, 0.35, 0.00)),
                ("红利60/国债25/金15", (0.60, 0.25, 0.15)),
                ("红利55/国债35/金10", (0.55, 0.35, 0.10)),
                ("红利50/国债35/金15", (0.50, 0.35, 0.15)),
                ("红利60/国债15/金25", (0.60, 0.15, 0.25))]

    print("==== 一、抽掉 2025 之后还成不成立 ====")
    print("%-22s %20s %20s" % ("核心配比", "含 2025（原口径）", "抽掉 2025"))
    for name, w in variants:
        r = blend_multi([r_div, r_bond, r_gold], w)
        a = stats(r)
        cut = r.loc[: "2024-12-31"].append(r.loc["2026-01-01":])
        b = stats(cut)
        print("%-22s %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
            name, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 二、黄金逐年对 60/40 账户的贡献（9% 权重 × 黄金年收益）====")
    tot = 0.0
    print("%-6s %10s %10s %10s" % ("年", "黄金收益", "贡献(百分点)", "累计贡献"))
    for y in range(2019, 2027):
        seg = r_gold.loc[str(y)]
        if not len(seg):
            continue
        g = (1 + seg).prod() - 1
        c = 0.09 * g * 100
        tot += g * 0.09
        print("%-6d %9.1f%% %9.1f %11.1f" % (y, g * 100, c, tot * 100))

    print("\n==== 三、三个子区间的表现（核心两版）====")
    spans = [("2019-2020", "2019-01-01", "2020-12-31"),
             ("2021-2023", "2021-01-01", "2023-12-31"),
             ("2024-2026", "2024-01-01", "2026-12-04")]
    for name, w in (("红利70/国债30", (0.70, 0.30, 0.00)),
                    ("红利60/国债25/金15", (0.60, 0.25, 0.15))):
        r = blend_multi([r_div, r_bond, r_gold], w)
        line = []
        for lab, a, b in spans:
            seg = r.loc[a:b]
            line.append("%s %.1f%%" % (lab, ((1 + seg).prod() ** (365.25 / max((seg.index[-1] - seg.index[0]).days, 1)) - 1) * 100))
        print("%-22s %s" % (name, "   ".join(line)))

    print("\n==== 四、黄金与红利的滚动 120 日相关 ====")
    roll = r_div.rolling(120).corr(r_gold).dropna()
    print("均值 %.2f，区间 [%.2f, %.2f]，为负的时间占比 %.0f%%" % (
        roll.mean(), roll.min(), roll.max(), (roll < 0).mean() * 100))


if __name__ == "__main__":
    main()
