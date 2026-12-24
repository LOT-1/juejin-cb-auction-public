# coding=utf-8
"""第六十五轮（仓位结构，历史脚本）：收尾扫三处仓位结构——卫星波动预算、单票上限、权重倾斜。

2026-12-24 起，`research_v65.json` 由执行时点审计 `lab_v65_01_execution_price.py` 生成；
本脚本仅保留为仓位结构实验，输出改到 `research_v65_legacy.json`，避免覆盖执行时点结果。

三个旋钮：
1. target_vol：现役 01=0.30、02=0.22。只验过"往上加没效果"，没验过往下压。
2. cap：单票权重上限（现役 0.85，等于不设）。压到 0.5/0.6/0.7 会强制多留国债。
3. weight_mode=rank：第一名拿 2/3、第二名 1/3（现役按波动倒数）。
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

PARTS = {"01": ((0.60, 0.25, 0.15), 0, 0.20, "01进攻", 0.30),
         "02": ((0.85, 0.00, 0.15), 200, 0.60, "02稳健", 0.22)}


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

    print("==== 1. 卫星波动预算 ====")
    for v in (0.24, 0.26, 0.28, 0.30, 0.32, 0.34):
        for tag in ("01", "02"):
            s, t = go(panel, tag, dict(target_vol=v))
            out["%s-vol%.2f" % (tag, v)] = dict(full=s, trades=t)
            show("%s vol=%.2f" % (tag, v), s, t)

    print("\n==== 2. 单票上限 ====")
    for c in (0.50, 0.60, 0.70, 0.85):
        for tag in ("01", "02"):
            s, t = go(panel, tag, dict(cap=c))
            out["%s-cap%.2f" % (tag, c)] = dict(full=s, trades=t)
            show("%s cap=%.2f" % (tag, c), s, t)

    print("\n==== 3. 权重倾斜 ====")
    for tag in ("01", "02"):
        s, t = go(panel, tag, dict(weight_mode="rank"))
        out["%s-rank" % tag] = dict(full=s, trades=t)
        show("%s weight=rank" % tag, s, t)

    with open(os.path.join(BASE, "research_v65_legacy.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v65_legacy.json")


if __name__ == "__main__":
    main()
