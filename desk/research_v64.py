# coding=utf-8
"""第六十四轮：单独审 stop_confirm=2——因为组合版的钱几乎全是 2020 年一年赚的。

第六十三轮的事实：confirm2+trail16 全期 26.52 vs 25.01，但 2020 一年 +93.1 vs +72.3，
2025 反而 −3.2；01 后半段回撤还变差 0.56。这是"单年贡献"，跟当年"核心加黄金 25%
靠黄金牛市"是同一类问题，按纪律不能直接采纳。

但 confirm2 单独看很干净：两盘收益都升、回撤都降、调仓还少了 12 次。
本轮回过头把 confirm2 单独过一遍四关——它如果是均匀的，就只要它，不要 trail。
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
    return stats(blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], cost)), r["trades"], r["_ret"]


def show(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-44s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]).loc[:S.RESEARCH_END]
    out = {}
    C2 = dict(stop_confirm=2)

    print("==== 1. 抗压：基线 vs confirm2 ====")
    for nm, over in (("基线", {}), ("confirm2", C2)):
        for label, cost, lag in (("常规", COST, 1), ("成本×2", COST * 2, 1),
                                  ("成本×3", COST * 3, 1), ("滞后两天", COST, 2)):
            for tag in ("01", "02"):
                s, t, _ = go(panel, tag, over, cost, lag)
                out["%s-%s-%s" % (tag, nm, label)] = dict(full=s, trades=t)
                show("%s %-9s %-8s" % (tag, nm, label), s, t)
            print("")

    print("==== 2. 前后半段 ====")
    mid = panel.index[len(panel) // 2]
    for tag in ("01", "02"):
        for half, sl in (("前", panel.loc[:mid]), ("后", panel.loc[mid:])):
            for nm, over in (("基线", {}), ("confirm2", C2)):
                core = S.core_ret(sl, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
                kw = S.sat_params(PARTS[tag][3])
                kw.update(over)
                r = bt.run2(sl, list(S.UNIVERSE), **kw)
                s = stats(blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], COST))
                out["%s-%s-%s" % (tag, half, nm)] = dict(full=s)
                show("%s %s半段 %s" % (tag, half, nm), s, r["trades"])

    print("==== 3. 逐年 ====")
    ys = {}
    for tag in ("01", "02"):
        for nm, over in (("base", {}), ("c2", C2)):
            s, t, ret = go(panel, tag, over)
            ys["%s-%s" % (tag, nm)] = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
    for k, v in ys.items():
        print("%-10s %s" % (k, " ".join("%d:%+.1f%%" % (y, v[y] * 100) for y in v.index)))

    with open(os.path.join(BASE, "research_v64_legacy.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": out, "yearly": {k: {str(i): float(x) for i, x in v.items()}
                                             for k, v in ys.items()}}, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v64_legacy.json")


if __name__ == "__main__":
    main()
