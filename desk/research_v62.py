# coding=utf-8
"""第六十二轮：两个还没碰过的小结构——急跌熔断的阈值、破位确认的天数。

1. crash_dd：指数从 60 日高点回撤超过这个数就全部转国债（现役 10%）。
   它在 2022/2024 年初那种急跌里救过命，但 10% 是不是太钝/太敏感没人验过。
2. stop_confirm：40 日线破位要连续几天才算数（现役 1 天，单日插针就清）。
3. 两个叠加，再看 trail16 在这两版之上是否还有增量。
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
    print("%-44s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]).loc[:S.RESEARCH_END]
    arms = [("基线", {})]
    for cd in (0.06, 0.08, 0.12, 0.15):
        arms.append(("crash_dd=%.0f%%" % (cd * 100), dict(crash_dd=cd)))
    for sc in (2, 3):
        arms.append(("stop_confirm=%d日" % sc, dict(stop_confirm=sc)))
    arms.append(("confirm2 + crash8", dict(stop_confirm=2, crash_dd=0.08)))
    arms.append(("trail16 + confirm2", dict(trail_pct=0.16, stop_confirm=2)))
    arms.append(("trail16 + crash8", dict(trail_pct=0.16, crash_dd=0.08)))

    out = {}
    for nm, over in arms:
        print("\n=== %s ===" % nm)
        for tag in ("01", "02"):
            s, t = go(panel, tag, over)
            out["%s-%s" % (tag, nm)] = dict(full=s, trades=t)
            show("%s %s" % (tag, nm), s, t)

    with open(os.path.join(BASE, "research_v62_legacy.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v62_legacy.json")


if __name__ == "__main__":
    main()
