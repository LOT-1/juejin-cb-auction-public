# -*- coding: utf-8 -*-
"""黄金既进核心、又留在卫星池里，会不会重复下注？
对比 卫星池含518880 / 不含518880，核心都用 红利60/国债25/金15。"""
import os

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE

BASE = os.path.dirname(os.path.abspath(__file__))
CORE_GOLD = (0.60, 0.25, 0.15)


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool15 = [s for s, _ in POOL[:15] if s in panel.columns]
    pool14 = [s for s in pool15 if s != "SHSE.518880"]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    core = blend_multi([px["SHSE.512890"].pct_change().fillna(0),
                        px["SHSE.511260"].pct_change().fillna(0),
                        px["SHSE.518880"].pct_change().fillna(0)], CORE_GOLD)

    for tag, pool in (("含黄金15只", pool15), ("不含黄金14只", pool14)):
        sat = run2(panel, pool, **dict(LIVE))["_ret"]
        print("\n=== 卫星池 %s ===" % tag)
        print("%-10s %20s %20s" % ("核心/卫星", "全期", "样本外"))
        for cw in (0.2, 0.3, 0.5, 0.6):
            r = blend_multi([core, sat], (cw, 1 - cw))
            a, b = stats(r), stats(r.loc["2024-01-01":])
            print("%-10s %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
                "%.0f/%.0f" % (cw * 100, (1 - cw) * 100),
                a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
                b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))


if __name__ == "__main__":
    main()
