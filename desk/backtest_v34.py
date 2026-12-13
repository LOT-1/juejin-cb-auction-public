# -*- coding: utf-8 -*-
"""第二十三轮：崩溃保护被否了，换两个更可能有效的方向。

v33 的结论很干净：深跌 15%/18% 的所有组合与基准一字不差——因为 52 周线在
指数跌 15% 之前就已经把仓位清零了，这条"保护"根本没机会触发。深跌 12% 才
偶尔触发，但收益掉得比回撤多。**否决。**

这一轮测另外两件：
 1) 黄金腿加趋势过滤：黄金跌破自己的 200 日线时，那 15% 转国债。
    针对的是 2026 年黄金 −20.1%、把核心拖进水下的情况。
 2) 换手死区在不同成本下的价值：成本 0.12% 时没用，0.24% 时呢？
"""
import json
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats
from backtest_v26 import blend_multi, LIVE

BASE = os.path.dirname(os.path.abspath(__file__))
POOL14 = [s for s, _ in POOL[:15] if s != "SHSE.518880"]


def core_variant(r_div, r_bond, r_gold, w, ma_days=None, partial=1.0):
    """w = (红利, 国债, 黄金)。ma_days 给定时，黄金跌破该均线就把黄金仓位
    的一部分（partial）转给国债。"""
    if ma_days is None:
        return blend_multi([r_div, r_bond, r_gold], w)
    px = (1 + r_gold).cumprod()
    ma = px.rolling(ma_days).mean()
    on = (px > ma).shift(1).fillna(False)
    w_gold = np.where(on, w[2], w[2] * (1 - partial))
    w_bond = w[1] + (w[2] - w_gold)
    out = w[0] * r_div + np.asarray(w_bond) * r_bond + np.asarray(w_gold) * r_gold
    return pd.Series(out, index=r_div.index)


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s in POOL14 if s in panel.columns]
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)
    sat = run2(panel, pool, **dict(LIVE))["_ret"]

    print("==== 一、黄金腿加趋势过滤（核心 60/25/15）====")
    print("%-26s %18s %18s %12s" % ("黄金腿规则", "全期", "2024 起", "2026 年"))
    rows = []
    variants = [("不设过滤（现役）", None, 0.0),
                ("跌破 200 日线全转国债", 200, 1.0),
                ("跌破 200 日线转一半", 200, 0.5),
                ("跌破 120 日线全转国债", 120, 1.0),
                ("跌破 120 日线转一半", 120, 0.5),
                ("跌破 60 日线全转国债", 60, 1.0)]
    for name, ma, part in variants:
        r = core_variant(r_div, r_bond, r_gold, (0.60, 0.25, 0.15), ma, part)
        a, b = stats(r), stats(r.loc["2024-01-01":])
        y26 = (1 + r.loc["2026-01-01":]).prod() - 1
        rows.append((name, r, a, b))
        print("%-26s %5.1f%%/%5.1f%%/%5.2f  %5.1f%%/%5.1f%%/%5.2f  %8.1f%%" % (
            name, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"], y26 * 100))

    print("\n==== 二、把最好的核心装进两个账户 ====")
    best = max(rows, key=lambda x: x[2]["sharpe"])
    print("采用核心：%s（夏普最高）" % best[0])
    print("%-10s %18s %18s" % ("账户", "全期", "2024 起"))
    for cw, name in ((0.2, "**ST"), (0.6, "***ST")):
        r = blend_multi([best[1], sat], (cw, 1 - cw))
        a, b = stats(r), stats(r.loc["2024-01-01":])
        print("%-10s %5.1f%%/%5.1f%%/%5.2f  %5.1f%%/%5.1f%%/%5.2f" % (
            name, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 三、换手死区（不同成本下）====")
    print("%-8s %-10s %8s %8s %7s" % ("成本", "死区", "年化", "回撤", "夏普"))
    for cost in (0.0012, 0.0024):
        for db in (0.0, 0.04, 0.08):
            s2 = run2(panel, pool, **dict(LIVE, cost=cost, deadband=db))["_ret"]
            r = blend_multi([best[1], s2], (0.2, 0.8), cost=0.0012)
            a = stats(r)
            print("%-8s %-10s %7.1f%% %7.1f%% %7.2f" % (
                "%.2f%%" % (cost * 100), "%.0f%%" % (db * 100),
                a["cagr"] * 100, a["mdd"] * 100, a["sharpe"]))

    print("\n==== 四、冠军核心的逐年（对比现役）====")
    now = core_variant(r_div, r_bond, r_gold, (0.60, 0.25, 0.15))
    print("%-6s %10s %12s" % ("年", "现役", best[0][:10]))
    for y in range(2019, 2027):
        a1 = (1 + now.loc[str(y)]).prod() - 1
        b1 = (1 + best[1].loc[str(y)]).prod() - 1
        print("%-6d %9.1f%% %11.1f%%" % (y, a1 * 100, b1 * 100))

    with open(os.path.join(BASE, "backtest_v34.json"), "w", encoding="utf-8") as f:
        json.dump([{"name": n, "all": a, "oos": b} for n, _, a, b in rows],
                  f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
