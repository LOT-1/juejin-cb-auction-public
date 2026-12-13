# coding=utf-8
"""第七十四轮：震荡市的两条结构性规则——无趋势区不给仓、指数动量二次确认。

2023 年卫星层 −5.9%，是"指数贴着 52 周线来回磨、档位一直给半仓、然后被止损甩下车"的典型。
两条候选规则：
1. dead_zone：|指数偏离 52 周线| < X% 时，当它没有趋势，一寸仓位都不给；
2. gate_mom：除了站上均线，还要求指数自身 N 周动量为正。
两条都不是调参，是换判据。两盘同测，并单看 2023。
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
    acct = blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], COST)
    return stats(acct), r["trades"], acct


def show(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-36s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    arms = [("基线", {}), ("dead_zone=1%", dict(dead_zone=0.01)),
            ("dead_zone=2%", dict(dead_zone=0.02)), ("dead_zone=3%", dict(dead_zone=0.03)),
            ("gate_mom=4周", dict(gate_mom=4)), ("gate_mom=8周", dict(gate_mom=8))]
    out = {}
    for nm, over in arms:
        print("\n=== %s ===" % nm)
        for tag in ("01", "02"):
            s, t, ret = go(panel, tag, over)
            out["%s-%s" % (tag, nm)] = dict(full=s, trades=t)
            show("%s %s" % (tag, nm), s, t)
            y = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
            out["%s-%s-year" % (tag, nm)] = {str(i): float(v) for i, v in y.items()}
            print("     2023 %+.1f%%  2021 %+.1f%%  2019 %+.1f%%" %
                  (y.get(2023, 0) * 100, y.get(2021, 0) * 100, y.get(2019, 0) * 100))

    with open(os.path.join(BASE, "research_v74.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("OUT research_v74.json")


if __name__ == "__main__":
    main()
