# coding=utf-8
"""第六十轮：给 trail=16% 做同口径对抗——基线也跑一遍 ×2/×3/滞后两天。

第五十九轮看到 trail 16% 是曲线峰（01 25.50/−10.51，02 19.37/−6.45），
但抗压只测了新策略一侧，没有同口径基线可比，不能下结论。
另外前半段升、后半段微降（01 17.02→16.69），要看清这点差距是不是成本造成的。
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


def go(panel, tag, over, cost=COST, lag=1):
    core = S.core_ret(panel, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
    kw = S.sat_params(PARTS[tag][3])
    kw.update(over)
    r = bt.run2(panel, list(S.UNIVERSE), cost=cost, lag=lag, **kw)
    return stats(blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], cost)), r["trades"]


def show(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-44s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    rows = []
    for nm, over in (("基线", {}), ("trail16", dict(trail_pct=0.16))):
        for stress, cost, lag in (("常规", COST, 1), ("成本×2", COST * 2, 1),
                                  ("成本×3", COST * 3, 1), ("滞后两天", COST, 2)):
            for tag in ("01", "02"):
                s, t = go(panel, tag, over, cost=cost, lag=lag)
                rows.append((tag, nm, stress, s, t))
                show("%s %-7s %-8s" % (tag, nm, stress), s, t)
            print("")

    out = {"%s-%s-%s" % (r[0], r[1], r[2]): dict(full=r[3], trades=r[4]) for r in rows}
    with open(os.path.join(BASE, "research_v60.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v60.json")


if __name__ == "__main__":
    main()
