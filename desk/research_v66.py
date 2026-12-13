# coding=utf-8
"""第六十六轮：三种没试过的排序口径——风险调整动量、52 周高点邻近度、两者对半。

动量策略最老的批评是"只买涨得最猛的，不看涨得稳不稳"。引擎里其实有三种现成的替代
排序（riskadj / high52 / mix52），一直没在本池子上验过。今天的最后一轮就扫它们。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
import backtest_v10 as bt
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S

PARTS = {"01": ((0.60, 0.25, 0.15), 0, 0.20, "01进攻"),
         "02": ((0.85, 0.00, 0.15), 200, 0.60, "02稳健")}


def go(panel, tag, over):
    core = S.core_ret(panel, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
    kw = S.sat_params(PARTS[tag][3])
    kw.update(over)
    r = bt.run2(panel, list(S.UNIVERSE), **kw)
    return stats(blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], COST)), r["trades"]


def show(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-40s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    out = {}
    for nm, kw in (("momentum（现役）", {}), ("riskadj 风险调整", dict(rank_mode="riskadj")),
                   ("high52 高点邻近", dict(rank_mode="high52")),
                   ("mix52 动量+高点", dict(rank_mode="mix52"))):
        print("\n=== %s ===" % nm)
        for tag in ("01", "02"):
            s, t = go(panel, tag, kw)
            out["%s-%s" % (tag, nm)] = dict(full=s, trades=t)
            show("%s %s" % (tag, nm), s, t)

    with open(os.path.join(BASE, "research_v66.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v66.json")


if __name__ == "__main__":
    main()
