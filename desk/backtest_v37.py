# -*- coding: utf-8 -*-
"""过热兑现回测。

灵感来自用户转的那条抖音（淘股吧"四阶段周期"）："板块一致高潮，是兑现卖点"。
现版引擎是纯动量——只会追强、周期到了才整体退，从不在单只标的高潮时减仓。
这是它唯一还没被测过的一维：不是止损（跌了才动），是止盈（涨疯了就动）。

测法：持仓标的近 heat_look 日涨幅 > heat_thr → 按 heat_cut 比例兑现转国债。
网格 3×4×2，同时看卫星腿与两个账户的混合结果。
"""
import itertools
import json
import math
import os

import numpy as np
import pandas as pd

from backtest_v2 import COST
from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi

BASE = os.path.dirname(os.path.abspath(__file__))
RISK = "SHSE.512890"
BOND = "SHSE.511260"
GOLD = "SHSE.518880"
BENCH = "SHSE.510300"

UNIVERSE = ["SHSE.510300", "SHSE.510500", "SZSE.159915", "SHSE.588000",
            "SHSE.512100", "SHSE.513100", "SHSE.512880", "SHSE.512480",
            "SHSE.515030", "SHSE.510880", "SHSE.513050", "SZSE.159920",
            "SHSE.512690", "SHSE.512010"]

CORE_PARTS = (0.60, 0.25, 0.15)   # 红利 / 国债 / 黄金


def stats(ret):
    ret = ret.dropna()
    eq = (1 + ret).cumprod()
    n = len(ret)
    cagr = eq.iloc[-1] ** (252.0 / n) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    return {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe, "n": n}


def core_ret(panel):
    legs = [panel[RISK].pct_change(), panel[BOND].pct_change(), panel[GOLD].pct_change()]
    return blend_multi(legs, list(CORE_PARTS), COST)


def account(core, sat, core_w):
    return blend_multi([core, sat], [core_w, 1.0 - core_w], COST)


def main():
    panel = load_panel(UNIVERSE + [RISK, BOND, GOLD])
    core = core_ret(panel)
    base_sat = run2(panel, UNIVERSE, **LIVE)
    print("数据 %s ~ %s" % (panel.index[0].date(), panel.index[-1].date()))
    print("\n基线卫星腿：%.1f%% / %.1f%% / %.2f（%d 次调仓）" % (
        base_sat["cagr"] * 100, base_sat["mdd"] * 100, base_sat["sharpe"], base_sat["trades"]))
    b2 = account(core, base_sat["_ret"], 0.20)
    b6 = account(core, base_sat["_ret"], 0.60)
    s2, s6 = stats(b2), stats(b6)
    print("基线 **ST  : %.1f%% / %.1f%% / %.2f" % (s2["cagr"] * 100, s2["mdd"] * 100, s2["sharpe"]))
    print("基线 ***ST : %.1f%% / %.1f%% / %.2f" % (s6["cagr"] * 100, s6["mdd"] * 100, s6["sharpe"]))

    rows = []
    print("\n%-6s %-6s %-5s | %-21s | %-21s | %-21s" % (
        "look", "thr", "cut", "卫星腿 年化/回撤/夏普", "**ST 年化/回撤/夏普", "***ST 年化/回撤/夏普"))
    print("-" * 100)
    for look, thr, cut in itertools.product([10, 20, 40], [0.15, 0.20, 0.25, 0.30], [0.5, 1.0]):
        kw = dict(LIVE)
        kw.update(heat_look=look, heat_thr=thr, heat_cut=cut)
        r = run2(panel, UNIVERSE, **kw)
        a2 = stats(account(core, r["_ret"], 0.20))
        a6 = stats(account(core, r["_ret"], 0.60))
        rows.append({"look": look, "thr": thr, "cut": cut,
                     "sat": {"cagr": r["cagr"], "mdd": r["mdd"], "sharpe": r["sharpe"],
                             "trades": r["trades"]},
                     "a2": a2, "a6": a6})
        print("%-6d %-6.0f%% %-5.1f | %5.1f%%/%6.1f%%/%.2f | %5.1f%%/%6.1f%%/%.2f | %5.1f%%/%6.1f%%/%.2f" % (
            look, thr * 100, cut,
            r["cagr"] * 100, r["mdd"] * 100, r["sharpe"],
            a2["cagr"] * 100, a2["mdd"] * 100, a2["sharpe"],
            a6["cagr"] * 100, a6["mdd"] * 100, a6["sharpe"]))

    # 排序：先看 **ST 的综合（年化 + 回撤），再看 ***ST
    def score(x):
        return x["a2"]["cagr"] + 0.5 * x["a2"]["mdd"] + x["a6"]["cagr"] + 0.5 * x["a6"]["mdd"]

    rows.sort(key=score, reverse=True)
    print("\n按综合分排名前 5：")
    for r in rows[:5]:
        print("  look=%-3d thr=%-4.0f%% cut=%.1f → **ST %.1f%%/%.1f%%  ***ST %.1f%%/%.1f%%  (卫星 %.1f%%/%.1f%%)" % (
            r["look"], r["thr"] * 100, r["cut"],
            r["a2"]["cagr"] * 100, r["a2"]["mdd"] * 100,
            r["a6"]["cagr"] * 100, r["a6"]["mdd"] * 100,
            r["sat"]["cagr"] * 100, r["sat"]["mdd"] * 100))

    payload = {"baseline": {"sat": {k: base_sat[k] for k in ("cagr", "mdd", "sharpe", "trades")},
                            "a2": s2, "a6": s6},
               "grid": rows}
    with open(os.path.join(BASE, "backtest_v37.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v37.json")


if __name__ == "__main__":
    main()
