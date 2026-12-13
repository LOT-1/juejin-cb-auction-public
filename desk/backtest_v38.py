# -*- coding: utf-8 -*-
"""v37 挖掘出来的"过热兑现"到底能不能上线——三关验证。

1. 样本内 / 样本外分家：2018-06~2023-12 与 2024-01~2026-12
2. 成本压力：0.12% → 0.24%（这条规则会多打交易）
3. 邻域稳定性：参数挪一格还在不在
"""
import json
import os

import numpy as np
import pandas as pd

from backtest_v2 import COST
from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi
from backtest_v37 import RISK, BOND, GOLD, UNIVERSE, CORE_PARTS, stats, core_ret, account

BASE = os.path.dirname(os.path.abspath(__file__))


def run_both(panel, core, kw):
    r = run2(panel, UNIVERSE, **kw)
    a2 = stats(account(core, r["_ret"], 0.20))
    a6 = stats(account(core, r["_ret"], 0.60))
    return r, a2, a6


def main():
    panel = load_panel(UNIVERSE + [RISK, BOND, GOLD])
    core = core_ret(panel)
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]
    core_is = core.loc[:"2023-12-31"]
    core_os = core.loc["2023-12-29":]

    best = dict(LIVE)
    best.update(heat_look=20, heat_thr=0.25, heat_cut=0.5)

    print("=" * 78)
    print("第一关：样本内 / 样本外")
    print("%-22s %22s %22s" % ("", "样本内 2018-06~2023-12", "样本外 2024-01~2026-12"))
    for tag, kw in [("基线", dict(LIVE)), ("过热 20/25%/半仓", best)]:
        ri, ai2, ai6 = run_both(IS, core_is, kw)
        ro, ao2, ao6 = run_both(OOS, core_os, kw)
        print("\n[%s]" % tag)
        print("  卫星 %.1f%%/%5.1f%%/%.2f      →  %.1f%%/%5.1f%%/%.2f" % (
            ri["cagr"] * 100, ri["mdd"] * 100, ri["sharpe"],
            ro["cagr"] * 100, ro["mdd"] * 100, ro["sharpe"]))
        print("  **ST  %.1f%%/%5.1f%%/%.2f      →  %.1f%%/%5.1f%%/%.2f" % (
            ai2["cagr"] * 100, ai2["mdd"] * 100, ai2["sharpe"],
            ao2["cagr"] * 100, ao2["mdd"] * 100, ao2["sharpe"]))
        print("  ***ST %.1f%%/%5.1f%%/%.2f      →  %.1f%%/%5.1f%%/%.2f" % (
            ai6["cagr"] * 100, ai6["mdd"] * 100, ai6["sharpe"],
            ao6["cagr"] * 100, ao6["mdd"] * 100, ao6["sharpe"]))

    print("\n" + "=" * 78)
    print("第二关：成本压力（全期）")
    print("%-14s %-8s | %-21s | %-21s" % ("方案", "成本", "**ST", "***ST"))
    for tag, kw in [("基线", dict(LIVE)), ("过热", best)]:
        for c in (0.0012, 0.0024):
            k = dict(kw)
            k["cost"] = c
            r, a2, a6 = run_both(panel, core, k)
            print("%-14s %-8.2f%% | %5.1f%%/%6.1f%%/%.2f | %5.1f%%/%6.1f%%/%.2f" % (
                tag, c * 100, a2["cagr"] * 100, a2["mdd"] * 100, a2["sharpe"],
                a6["cagr"] * 100, a6["mdd"] * 100, a6["sharpe"]))

    print("\n" + "=" * 78)
    print("第三关：邻域（全期，卫星腿 + 两账户年化）")
    print("%-6s %-6s %-5s | %-14s | %-8s | %-8s | %-6s" % (
        "look", "thr", "cut", "卫星 年化/回撤", "**ST", "***ST", "调仓次"))
    for look in (15, 20, 25, 30):
        for thr in (0.20, 0.25, 0.30):
            for cut in (0.4, 0.5, 0.6):
                k = dict(LIVE)
                k.update(heat_look=look, heat_thr=thr, heat_cut=cut)
                r, a2, a6 = run_both(panel, core, k)
                print("%-6d %-6.0f%% %-5.1f | %5.1f%%/%6.1f%% | %5.1f%%   | %5.1f%%   | %-6d" % (
                    look, thr * 100, cut, r["cagr"] * 100, r["mdd"] * 100,
                    a2["cagr"] * 100, a6["cagr"] * 100, r["trades"]))

    print("\n" + "=" * 78)
    print("触发频率（基线 vs 过热 20/25%/半仓，逐年）")
    b = run2(panel, UNIVERSE, **LIVE)
    h = run2(panel, UNIVERSE, **best)
    yr = h["_ret"].groupby(h["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
    yb = b["_ret"].groupby(b["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
    print("%-8s %10s %10s %10s" % ("年份", "基线", "过热", "差"))
    for y in sorted(set(yr.index) | set(yb.index)):
        print("%-8d %9.1f%% %9.1f%% %9.1f%%" % (
            y, (yb.get(y, float("nan")) * 100), (yr.get(y, float("nan")) * 100),
            (yr.get(y, float("nan")) - yb.get(y, float("nan"))) * 100))


if __name__ == "__main__":
    main()
