# -*- coding: utf-8 -*-
"""第十六轮：把"卫星"本身再压一遍，同时把有效前沿补齐。

两件事：
 1) 卫星的风控口径从没被单独扫过（只扫过动量窗口、止损线、排序法）。
    这次把 均线周数 / 连续仓位的带宽 / 急跌阈值 三个维度做网格，
    每个候选都单列 2024 年起的样本外，凡是只靠一段行情撑起来的直接淘汰。
 2) 核心腿目前是 红利 70 / 国债 30。测一下掺黄金能不能更好，
    并且把 20/80、30/70 这几档补上——**ST 现在是纯卫星，
    如果 30/70 的风险调整后收益更高，它就该换成核心+卫星。
"""
import json
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v2 import POOL, BONDS
from backtest_v25 import stats

BASE = os.path.dirname(os.path.abspath(__file__))
COST = 0.0012
LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80, target_vol=0.22)


def blend_multi(rets, weights, cost=COST):
    """月初定权重、月内漂移；月末拉回目标，按各腿漂移额收成本。"""
    idx = rets[0].index
    for r in rets[1:]:
        idx = idx.intersection(r.index)
    arrs = [r.loc[idx].values for r in rets]
    w = list(weights)
    out = []
    last_m = None
    for i, dt in enumerate(idx):
        m = (dt.year, dt.month)
        fee = 0.0
        if m != last_m:
            tot = sum(w)
            fee = sum(abs(w[k] / tot - weights[k]) for k in range(len(w))) * cost
            w = list(weights)
            last_m = m
        p = sum(w[k] * arrs[k][i] for k in range(len(w)))
        for k in range(len(w)):
            w[k] *= 1 + arrs[k][i]
        out.append(p - fee)
    return pd.Series(out, index=idx)


def main():
    panel = load_panel([s for s, _ in POOL + BONDS] + ["SHSE.512890"])
    pool = [s for s, _ in POOL[:15] if s in panel.columns]

    print("==== 一、卫星风控口径网格（纯卫星，全期 vs 2024 起样本外）====")
    print("%-28s %18s %18s" % ("配置", "全期 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    grid = []
    for rw in (36, 40, 44, 52, 60):
        for gb in (0.02, 0.03, 0.04):
            for cd in (0.08, 0.10, 0.12):
                ret = run2(panel, pool, **dict(LIVE, regime_weeks=rw,
                                               graded_band=gb, crash_dd=cd))["_ret"]
                a = stats(ret)
                b = stats(ret.loc["2024-01-01":])
                grid.append(dict(rw=rw, gb=gb, cd=cd, all=a, oos=b, ret=ret))
    grid.sort(key=lambda x: -x["all"]["sharpe"])
    for g in grid[:8]:
        print("%-28s %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
            "均线%d周 带宽%.2f 熔断%.2f" % (g["rw"], g["gb"], g["cd"]),
            g["all"]["cagr"] * 100, g["all"]["mdd"] * 100, g["all"]["sharpe"],
            g["oos"]["cagr"] * 100, g["oos"]["mdd"] * 100, g["oos"]["sharpe"]))
    base = [g for g in grid if g["rw"] == 52 and g["gb"] == 0.02 and g["cd"] == 0.10][0]
    print("基准（现役 52/0.02/0.10）        %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
        base["all"]["cagr"] * 100, base["all"]["mdd"] * 100, base["all"]["sharpe"],
        base["oos"]["cagr"] * 100, base["oos"]["mdd"] * 100, base["oos"]["sharpe"]))

    best = grid[0]
    print("\n冠军逐年（%d周/%.2f/%.2f）:" % (best["rw"], best["gb"], best["cd"]))
    y = best["ret"].groupby(best["ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
    print("  " + "  ".join("%d:%.0f%%" % (i, v * 100) for i, v in y.items()))

    print("\n==== 二、核心腿掺黄金（月度再平衡+成本）====")
    px = panel[["SHSE.512890", "SHSE.511260", "SHSE.518880"]].dropna()
    r_div = px["SHSE.512890"].pct_change().fillna(0)
    r_bond = px["SHSE.511260"].pct_change().fillna(0)
    r_gold = px["SHSE.518880"].pct_change().fillna(0)
    print("%-24s %18s %18s" % ("核心配比", "全期", "样本外"))
    cores = {}
    for name, wgt in [("红利70/国债30", (0.7, 0.3, 0.0)),
                      ("红利60/国债25/金15", (0.6, 0.25, 0.15)),
                      ("红利55/国债25/金20", (0.55, 0.25, 0.20)),
                      ("红利50/国债25/金25", (0.50, 0.25, 0.25)),
                      ("红利70/国债20/金10", (0.70, 0.20, 0.10))]:
        r = blend_multi([r_div, r_bond, r_gold], wgt)
        a = stats(r)
        b = stats(r.loc["2024-01-01":])
        cores[name] = r
        print("%-24s %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
            name, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))
    print("（黄金 518880 在 2019-2023 与 2024 之后都涨，属于同向增强而非独立分散，")
    print("  掺金只提高收益、不降低回撤的话，就不是结构改进，只是加大风险敞口。）")

    print("\n==== 三、有效前沿补齐（核心=红利70/国债30，卫星=现役）====")
    sat = base["ret"]
    print("%-12s %18s %18s" % ("核心/卫星", "全期", "样本外"))
    rows = []
    for cw in (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 1.0):
        r = blend_multi([cores["红利70/国债30"], sat], (cw, 1 - cw))
        a = stats(r)
        b = stats(r.loc["2024-01-01":])
        print("%-12s %6.1f%%/%6.1f%%/%5.2f   %6.1f%%/%6.1f%%/%5.2f" % (
            "%.0f/%.0f" % (cw * 100, (1 - cw) * 100),
            a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))
        rows.append(dict(core=cw, all=a, oos=b))

    out = dict(grid=[{k: v for k, v in g.items() if k != "ret"} for g in grid],
               frontier=rows, cores=list(cores))
    with open(os.path.join(BASE, "backtest_v26.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v26.json")


if __name__ == "__main__":
    main()
