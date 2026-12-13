# -*- coding: utf-8 -*-
"""第二十二轮：动量崩溃保护到底有没有用。

上一轮研究给的建议是：指数从 60 日高点跌超 15% 后的 20 个交易日里，把卫星仓位
打对折。这一轮把它做成可回测的参数，扫三档深度 × 三档窗口 × 两种折扣，并且
对每个候选单列 2024 年起的样本外。验不过就不上。
"""
import json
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
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    core = blend_multi([px["SHSE.512890"].pct_change().fillna(0),
                        px["SHSE.511260"].pct_change().fillna(0),
                        px["SHSE.518880"].pct_change().fillna(0)], CORE_GOLD)

    base = run2(panel, pool, **dict(LIVE))["_ret"]
    b = stats(base)
    print("基准（无保护）   纯卫星 %6.1f%%/%6.1f%%/%5.2f   2024起 %6.1f%%/%6.1f%%/%5.2f" % (
        b["cagr"] * 100, b["mdd"] * 100, b["sharpe"],
        stats(base.loc["2024-01-01":])["cagr"] * 100,
        stats(base.loc["2024-01-01":])["mdd"] * 100,
        stats(base.loc["2024-01-01":])["sharpe"]))

    print("\n==== 崩溃保护网格（纯卫星）====")
    print("%-30s %20s %20s" % ("配置", "全期", "2024 起"))
    rows = []
    for deep in (0.12, 0.15, 0.18):
        for win in (10, 20, 30):
            for mult in (0.5, 0.0):
                r = run2(panel, pool, **dict(LIVE, crash_deep=deep,
                                             crash_win=win, crash_mult=mult))["_ret"]
                a1, b1 = stats(r), stats(r.loc["2024-01-01":])
                rows.append(dict(deep=deep, win=win, mult=mult, ret=r, all=a1, oos=b1))
                print("%-30s %5.1f%%/%5.1f%%/%5.2f   %5.1f%%/%5.1f%%/%5.2f" % (
                    "深跌%.0f%% 窗口%d日 折扣%.1f" % (deep * 100, win, mult),
                    a1["cagr"] * 100, a1["mdd"] * 100, a1["sharpe"],
                    b1["cagr"] * 100, b1["mdd"] * 100, b1["sharpe"]))

    rows.sort(key=lambda x: -(x["all"]["sharpe"] + x["oos"]["sharpe"]))
    print("\n==== 前五名装进账户 ====")
    print("%-26s %-8s %18s %18s" % ("配置", "账户", "全期", "2024 起"))
    picked = rows[:5]
    for row in picked:
        for cw, name in ((0.6, "***ST"), (0.2, "**ST")):
            r = blend_multi([core, row["ret"]], (cw, 1 - cw))
            a1, b1 = stats(r), stats(r.loc["2024-01-01":])
            print("%-26s %-8s %5.1f%%/%5.1f%%/%5.2f  %5.1f%%/%5.1f%%/%5.2f" % (
                "深跌%.0f%% 窗%d 折%.1f" % (row["deep"] * 100, row["win"], row["mult"]),
                name, a1["cagr"] * 100, a1["mdd"] * 100, a1["sharpe"],
                b1["cagr"] * 100, b1["mdd"] * 100, b1["sharpe"]))

    print("\n==== 冠军逐年（纯卫星）====")
    win_row = picked[0]
    y = win_row["ret"].groupby(win_row["ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
    base_y = base.groupby(base.index.year).apply(lambda x: (1 + x).prod() - 1)
    print("%-6s %10s %10s" % ("年", "无保护", "有保护"))
    for i in y.index:
        print("%-6d %9.1f%% %9.1f%%" % (i, base_y.get(i, 0) * 100, y[i] * 100))

    with open(os.path.join(BASE, "backtest_v33.json"), "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in r.items() if k != "ret"} for r in rows],
                  f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v33.json")


if __name__ == "__main__":
    main()
