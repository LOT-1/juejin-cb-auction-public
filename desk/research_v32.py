# -*- coding: utf-8 -*-
"""统一口径（252 交易日年化）的腿表 + 抽掉 2020 的检验。"""
import os

import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE

BASE = os.path.dirname(os.path.abspath(__file__))
CORE_GOLD = (0.60, 0.25, 0.15)
POOL14 = [s for s, _ in POOL[:15] if s != "SHSE.518880"]


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s in POOL14 if s in panel.columns]
    sat = run2(panel, pool, **dict(LIVE))["_ret"]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)
    core = blend_multi([r_div, r_bond, r_gold], CORE_GOLD)
    aggr = blend_multi([core, sat], (0.2, 0.8))
    std = blend_multi([core, sat], (0.6, 0.4))
    hs = panel["SHSE.510300"].pct_change().fillna(0)

    print("==== 统一口径（252 交易日年化）====")
    print("%-16s %8s %8s %7s %7s" % ("腿", "年化", "回撤", "夏普", "波动"))
    for name, r in (("红利 512890", r_div), ("国债 511260", r_bond),
                    ("黄金 518880", r_gold), ("核心 60/25/15", core),
                    ("卫星 动量轮动", sat), ("**ST 20/80", aggr),
                    ("***ST 60/40", std), ("沪深300", hs)):
        s = stats(r)
        print("%-16s %7.1f%% %7.1f%% %7.2f %6.1f%%" % (
            name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"],
            float(r.std()) * (252 ** 0.5) * 100))

    print("\n==== 抽掉 2020 一年（那年卫星涨 49%）====")
    print("%-14s %10s %10s" % ("组合", "含2020", "抽掉2020"))
    for name, r in (("**ST 20/80", aggr), ("***ST 60/40", std),
                    ("纯卫星", sat), ("沪深300", hs)):
        a = stats(r)["cagr"]
        cut = r.loc[:"2020-12-31"].append(r.loc["2021-01-01":])
        b = stats(cut)["cagr"]
        print("%-14s %9.1f%% %9.1f%%" % (name, a * 100, b * 100))

    print("\n==== 抽掉最好的那一年（逐年留一法）====")
    for name, r in (("**ST 20/80", aggr), ("***ST 60/40", std)):
        best, worst = None, None
        for y in range(2019, 2027):
            cut = r.loc[:str(y - 1) + "-12-31"].append(r.loc[str(y + 1) + "-01-01":])
            if len(cut) < 500:
                continue
            c = stats(cut)["cagr"]
            if best is None or c > best[1]:
                best = (y, c)
            if worst is None or c < worst[1]:
                worst = (y, c)
        print("%-12s 去掉最好年份(%d)后 %.1f%%；去掉最差年份(%d)后 %.1f%%" % (
            name, best[0], best[1] * 100, worst[0], worst[1] * 100))


if __name__ == "__main__":
    main()
