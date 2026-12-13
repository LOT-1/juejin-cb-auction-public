# coding=utf-8
"""第四十四轮：只动"钱怎么分配"，不动选股逻辑。

上一轮证明扩池没好处（加 7 只全上，年化从 18.6% 掉到 15.3%）。这一轮
去测三个真正决定收益量级的东西：

一、卫星的波动预算（TARGET_VOL 22%~50%）。这是仓位的总开关，不是信号。
二、核心腿的成分与"红利腿自己的趋势闸"。红利是账户里唯一稳定收租的腿，
    但它也有 2018 下半年、2022 那种回撤年份，给它加一条 200 日线闸值不值？
三、持仓数 1 / 2 / 3，以及防守时"在债券里挑最强的"能不能多赚一点。

评价口径固定：全期 + 四个子区间 + 最大回撤 + 卡玛。抬收益必然抬回撤，
所以最后按"卡玛"排序，而不是只看年化。
"""
import json
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi
from backtest_v37 import stats
from backtest_v2 import COST

BENCH = "SHSE.510300"
RISK = "SHSE.512890"
BOND = "SHSE.511260"
GOLD = "SHSE.518880"

BASE14 = ["SHSE.510300", "SHSE.510500", "SZSE.159915", "SHSE.588000",
          "SHSE.512100", "SHSE.513100", "SHSE.512880", "SHSE.512480",
          "SHSE.515030", "SHSE.510880", "SHSE.513050", "SZSE.159920",
          "SHSE.512690", "SHSE.512010"]


def windows():
    return [("2018-06", "2020-12"), ("2021-01", "2022-12"),
            ("2023-01", "2024-12"), ("2025-01", "2026-12")]


def core_ret(panel, parts=(0.60, 0.25, 0.15), gold_gate=True, risk_ma=None):
    """核心腿。risk_ma 给红利腿单加一条均线闸，跌破就把这份并给国债。"""
    r_risk = panel[RISK].pct_change()
    r_bond = panel[BOND].pct_change()
    r_gold = panel[GOLD].pct_change()

    flips = 0
    if risk_ma:
        on = (panel[RISK] > panel[RISK].rolling(risk_ma).mean()).astype(float)
        flips += int((on.diff().abs() > 0.5).sum())
        r_risk = r_risk.where(on > 0.5, r_bond)

    if gold_gate:
        g = (panel[GOLD] > panel[GOLD].rolling(60).mean()).astype(float)
        flips += int((g.diff().abs() > 0.5).sum())
        sleeve = r_gold.where(g > 0.5, r_bond)
    else:
        sleeve = r_gold

    ret = parts[0] * r_risk + parts[1] * r_bond + parts[2] * sleeve
    ret = ret.dropna()
    weight_of_switch = 0.0
    if risk_ma:
        weight_of_switch += parts[0]
    if gold_gate:
        weight_of_switch += parts[2]
    return ret - (flips * COST * weight_of_switch) / len(ret)


def rep(label, ev, sat):
    w = ev["wins"]
    calmar = ev["full"]["cagr"] / abs(ev["full"]["mdd"]) if ev["full"]["mdd"] else 0
    return "%-18s %5.1f%% %6.1f%% %.2f %.2f | %s | 调仓%3d" % (
        label, ev["full"]["cagr"] * 100, ev["full"]["mdd"] * 100,
        ev["full"]["sharpe"], calmar,
        " ".join("%+5.1f%%" % (x * 100) if x == x else "  -  " for x in w), sat["trades"])


def eval_co(panel, syms, vol, core, core_w, **kw):
    r = run2(panel, syms, **dict(LIVE, target_vol=vol))
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    full = stats(acct)
    wins = []
    for a, b in windows():
        s = acct.loc[a:b]
        wins.append(stats(s)["cagr"] if len(s) > 40 else float("nan"))
    return dict(full=full, wins=wins,
                sat=dict(cagr=r["cagr"], mdd=r["mdd"], sharpe=r["sharpe"], trades=r["trades"]))


def main():
    panel = load_panel(BASE14 + [RISK, BOND, GOLD, "SHSE.511010", "SHSE.511880"])
    out = {}

    print("=== 一、卫星波动预算（01 口径 core_w=0.20，核心=现行 60/25/15+黄金闸）===")
    core = core_ret(panel)
    base = None
    for vol in (0.22, 0.26, 0.30, 0.34, 0.38, 0.42, 0.50):
        ev = eval_co(panel, BASE14, vol, core, 0.20)
        out["vol%.2f" % vol] = ev
        print(rep("TARGET_VOL %.2f" % vol, ev, ev["sat"]))
        if abs(vol - 0.30) < 1e-9:
            base = ev
    print("\n  卫星腿自身：")
    for vol in (0.22, 0.30, 0.38, 0.50):
        r = run2(panel, BASE14, **dict(LIVE, target_vol=vol))
        print("    vol %.2f → 卫星 %.1f%%/%6.1f%%/%.2f" % (
            vol, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"]))

    print("\n=== 二、核心腿成分（卫星固定 30%% / core_w=0.20）===")
    variants = [
        ("60/25/15 现行", dict(parts=(0.60, 0.25, 0.15))),
        ("70/20/10", dict(parts=(0.70, 0.20, 0.10))),
        ("80/15/05", dict(parts=(0.80, 0.15, 0.05))),
        ("50/35/15", dict(parts=(0.50, 0.35, 0.15))),
        ("红利200闸 60/25/15", dict(parts=(0.60, 0.25, 0.15), risk_ma=200)),
        ("红利200闸 80/15/05", dict(parts=(0.80, 0.15, 0.05), risk_ma=200)),
        ("100%红利 200闸", dict(parts=(1.0, 0.0, 0.0), risk_ma=200, gold_gate=False)),
        ("黄金不加闸 60/25/15", dict(parts=(0.60, 0.25, 0.15), gold_gate=False)),
    ]
    for label, kw in variants:
        c = core_ret(panel, **kw)
        s = stats(c)
        ev = eval_co(panel, BASE14, 0.30, c, 0.20)
        out["core:" + label] = ev
        print(rep(label, ev, ev["sat"]) + "  核心 %.1f%%/%5.1f%%/%.2f" % (
            s["cagr"] * 100, s["mdd"] * 100, s["sharpe"]))

    print("\n=== 三、持仓数与选法（卫星 30%%）===")
    for hn, sel in ((1, "momentum"), (2, "momentum"), (3, "momentum"),
                    (2, "blend"), (2, "pullback")):
        r = run2(panel, BASE14, **dict(LIVE, target_vol=0.30, top_n=hn, select=sel))
        acct = blend_multi([core, r["_ret"]], [0.20, 0.80], COST)
        s = stats(acct)
        print("  top%d/%-9s 账户 %5.1f%%/%6.1f%%/%.2f   卫星 %5.1f%%/%6.1f%%/%.2f" % (
            hn, sel, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"],
            r["cagr"] * 100, r["mdd"] * 100, r["sharpe"]))

    print("\n=== 四、防守时在债券里挑最强（off_pick=best）===")
    for op in ("bond", "best"):
        r = run2(panel, BASE14, **dict(LIVE, target_vol=0.30, off_pick=op))
        acct = blend_multi([core, r["_ret"]], [0.20, 0.80], COST)
        s = stats(acct)
        print("  off_pick=%-5s 账户 %5.1f%%/%6.1f%%/%.2f   卫星 %5.1f%%/%6.1f%%/%.2f" % (
            op, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"],
            r["cagr"] * 100, r["mdd"] * 100, r["sharpe"]))

    print("\n=== 五、稳健盘口径复核（core_w=0.60）===")
    for vol in (0.16, 0.22, 0.28, 0.34):
        ev = eval_co(panel, BASE14, vol, core, 0.60)
        print(rep("稳 vol%.2f" % vol, ev, ev["sat"]))

    with open(os.path.join(BASE, "research_v44.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"full": v["full"], "wins": v["wins"], "sat": v["sat"]}
                   for k, v in out.items()}, f, ensure_ascii=False, indent=1)
    print("\nSAVED research_v44.json")


if __name__ == "__main__":
    main()
