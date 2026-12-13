# coding=utf-8
"""第四十三轮：把没进过场的 7 只 ETF 逐个塞进卫星池，看谁真能加分。

现役卫星池是 14 只。本地数据里还躺着 7 只从未进入 v5 实测的品种：
有色、煤炭、军工、银行、豆粕、日经、德国。它们与池内品种的相关性更低
（商品、海外、低估值权重），理论上能给动量引擎多提供"不同源"的候选。

方法：每次只加一只，看卫星腿与两个账户在四个子区间上的变化；只有
"全期不降 + 至少三个子区间改善"的品种才算数，避免被某一段行情骗。

产出 research_v43.json，供后面写进 main.py 时引用。
"""
import json
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.join(os.path.dirname(BASE), "paper"))

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
from core import gated_core

BENCH = "SHSE.510300"
BASE14 = ["SHSE.510300", "SHSE.510500", "SZSE.159915", "SHSE.588000",
          "SHSE.512100", "SHSE.513100", "SHSE.512880", "SHSE.512480",
          "SHSE.515030", "SHSE.510880", "SHSE.513050", "SZSE.159920",
          "SHSE.512690", "SHSE.512010"]

NEW = {
    "SHSE.512400": "有色",
    "SHSE.515220": "煤炭",
    "SHSE.512660": "军工",
    "SHSE.512800": "银行",
    "SZSE.159985": "豆粕",
    "SHSE.513520": "日经",
    "SHSE.513030": "德国",
}


def windows():
    return [("2018-06", "2020-12"), ("2021-01", "2022-12"),
            ("2023-01", "2024-12"), ("2025-01", "2026-12")]


def slice_stats(ret, a, b):
    s = ret.loc[a:b]
    if len(s) < 40:
        return None
    return stats(s)


def evaluate(panel, syms, vol, core_w, core):
    r = run2(panel, syms, **dict(LIVE, target_vol=vol))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        w = slice_stats(acct, a, b)
        wins.append(w["cagr"] if w else float("nan"))
    return dict(full=full, wins=wins, sat=dict(cagr=r["cagr"], mdd=r["mdd"],
                                               sharpe=r["sharpe"], trades=r["trades"]),
                _ret=acct)


def line(label, ev):
    w = ev["wins"]
    return "%-14s %5.1f%%/%6.1f%%/%.2f  窗口 %s  调仓 %d" % (
        label, ev["full"]["cagr"] * 100, ev["full"]["mdd"] * 100, ev["full"]["sharpe"],
        " ".join("%+5.1f%%" % (x * 100) if x == x else "   -  " for x in w),
        ev["sat"]["trades"])


def main():
    all_syms = BASE14 + list(NEW) + ["SHSE.512890", "SHSE.511260", "SHSE.518880",
                                     "SHSE.511010", "SHSE.511880"]
    panel = load_panel(all_syms)
    core = gated_core(panel)
    print("区间 %s ~ %s，核心腿（带黄金60日闸）夏普 %.2f" % (
        panel.index[0].date(), panel.index[-1].date(), stats(core)["sharpe"]))

    results = {}
    print("\n=== 一、逐个加品种（01 口径：卫星 30%% 波动 / 核心 20%%）===")
    for label, syms, vol, cw in [("基线14", BASE14, 0.30, 0.20)]:
        ev = evaluate(panel, syms, vol, cw, core)
        results[label] = {k: v for k, v in ev.items() if k != "_ret"}
        print(line(label, ev))

    for sym, name in NEW.items():
        ev = evaluate(panel, BASE14 + [sym], 0.30, 0.20, core)
        results["+" + name] = {k: v for k, v in ev.items() if k != "_ret"}
        print(line("+" + name, ev))

    combos = [("周期4", ["SHSE.512400", "SHSE.515220", "SHSE.512660", "SHSE.512800"]),
              ("海外商品3", ["SZSE.159985", "SHSE.513520", "SHSE.513030"]),
              ("全部7", list(NEW))]
    for label, add in combos:
        ev = evaluate(panel, BASE14 + add, 0.30, 0.20, core)
        results[label] = {k: v for k, v in ev.items() if k != "_ret"}
        print(line(label, ev))

    # 稳健盘口径再验一遍入围者
    print("\n=== 二、稳健盘口径（卫星 22%% 波动 / 核心 60%%）===")
    for label, syms in [("基线14", BASE14), ("全部7", BASE14 + list(NEW))]:
        ev = evaluate(panel, syms, 0.22, 0.60, core)
        results["稳-" + label] = {k: v for k, v in ev.items() if k != "_ret"}
        print(line("稳" + label, ev))

    with open(os.path.join(BASE, "research_v43.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "sat": v["sat"]}
                   for k, v in results.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v43.json")


if __name__ == "__main__":
    main()
