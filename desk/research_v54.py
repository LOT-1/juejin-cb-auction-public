# coding=utf-8
"""第五十四轮：把"换标的"和"换风控基准"这两类还没扫过的维度测一遍。

前面所有轮次都在调参数、调配比，但有三种东西从没换过：
  1. 风控基准永远是沪深300（52 周线看它）——换成中证500/1000 会怎样；
  2. 债券腿永远是十年国债 511260——换成 5 年国债、货币 ETF 会怎样；
  3. 红利腿永远是红利低波 512890——换成普通红利 510880 会怎样；
  4. 风控回看周数 52 是从月度/季度惯例来的——26/39/65/78 会怎样。

这四类都是"换零件"，不是"拧旋钮"，如果哪个真能加分，是结构性改进。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import pandas as pd
from backtest_v3 import load_panel
import backtest_v10 as bt10
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S

GOLD = "SHSE.518880"
BENCH = "SHSE.510300"
POOL = list(S.UNIVERSE)
COST_CORE = 0.0012


def cre(panel, sym_risk="SHSE.512890", sym_bond="SHSE.511260", sym_gold=GOLD,
        parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=60):
    """与 strategy_v51.core_ret 同逻辑，但三条腿的标的可以换。"""
    r_risk = panel[sym_risk].pct_change()
    r_bond = panel[sym_bond].pct_change()
    r_gold = panel[sym_gold].pct_change() if parts[2] > 0 else r_bond

    flips, switched = 0, 0.0
    if risk_ma:
        on = (panel[sym_risk] > panel[sym_risk].rolling(risk_ma).mean()).astype(float)
        flips += int((on.diff().abs() > 0.5).sum())
        switched += parts[0]
        r_risk = r_risk.where(on > 0.5, r_bond)
    if parts[2] > 0:
        g = (panel[sym_gold] > panel[sym_gold].rolling(gold_ma).mean()).astype(float)
        flips += int((g.diff().abs() > 0.5).sum())
        switched += parts[2]
        r_gold = r_gold.where(g > 0.5, r_bond)

    ret = parts[0] * r_risk + parts[1] * r_bond + parts[2] * r_gold
    ret = ret.dropna()
    return ret - (flips * COST_CORE * switched) / len(ret)


def fmt(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-26s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))
    return dict(full=s, calmar=calmar, trades=trades)


def run(panel, core, cw, profile, bench=None, **kw):
    old = bt10.BENCH
    if bench:
        bt10.BENCH = bench
    try:
        p = S.sat_params(profile)
        p.update(kw)
        r = bt10.run2(panel, POOL, **p)
    finally:
        bt10.BENCH = old
    acct = blend_multi([core, r["_ret"]], [cw, 1.0 - cw], COST)
    return stats(acct), r["trades"]


def main():
    need = ["SHSE.512890", "SHSE.510880", "SHSE.511260", "SHSE.511010",
            "SHSE.511880", GOLD, "SHSE.510300", "SHSE.510500", "SHSE.512100"]
    panel = load_panel(POOL + need)
    out = {}

    c01 = cre(panel)
    c02 = cre(panel, parts=(0.85, 0.00, 0.15), risk_ma=200)

    print("=== A. 风控回看周数（01 进攻，核心 20%）===")
    for w in (26, 39, 52, 65, 78):
        s, t = run(panel, c01, 0.20, "01进攻", regime_weeks=w)
        out["01-week%d" % w] = fmt("52周线看 %d 周" % w, s, t)

    print("\n=== B. 风控基准换指数（01 进攻）===")
    for b, nm in (("SHSE.510300", "沪深300"), ("SHSE.510500", "中证500"),
                  ("SHSE.512100", "中证1000")):
        s, t = run(panel, c01, 0.20, "01进攻", bench=b)
        out["01-bench-" + nm] = fmt("基准 %s" % nm, s, t)

    print("\n=== C. 债券腿换标的（01 进攻 / 02 稳健）===")
    for b, nm in (("SHSE.511260", "十年国债"), ("SHSE.511010", "国债ETF"),
                  ("SHSE.511880", "货币ETF")):
        for tag, cw, prof, parts, rma in (("01", 0.20, "01进攻", (0.60, 0.25, 0.15), 0),
                                          ("02", 0.60, "02稳健", (0.85, 0.00, 0.15), 200)):
            c = cre(panel, sym_bond=b, parts=parts, risk_ma=rma)
            s, t = run(panel, c, cw, prof)
            out["%s-bond-%s" % (tag, nm)] = fmt("%s 债腿 %s" % (tag, nm), s, t)

    print("\n=== D. 红利腿换标的 ===")
    for r, nm in (("SHSE.512890", "红利低波512890"), ("SHSE.510880", "红利510880")):
        c1 = cre(panel, sym_risk=r)
        s, t = run(panel, c1, 0.20, "01进攻")
        out["01-risk-" + nm] = fmt("01 " + nm, s, t)
        c2 = cre(panel, sym_risk=r, parts=(0.85, 0.00, 0.15), risk_ma=200)
        s, t = run(panel, c2, 0.60, "02稳健")
        out["02-risk-" + nm] = fmt("02 " + nm, s, t)

    print("\n=== E. 黄金闸的均线（01 / 02）===")
    for gm in (60, 90, 120, 200):
        c1 = cre(panel, gold_ma=gm)
        s, t = run(panel, c1, 0.20, "01进攻")
        out["01-gold%d" % gm] = fmt("01 黄金闸 %d 日" % gm, s, t)
        c2 = cre(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=gm)
        s, t = run(panel, c2, 0.60, "02稳健")
        out["02-gold%d" % gm] = fmt("02 黄金闸 %d 日" % gm, s, t)

    with open(os.path.join(BASE, "research_v54.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v54.json")


if __name__ == "__main__":
    main()
