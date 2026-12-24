# coding=utf-8
"""第六十三轮：把"破位确认两天 + 移动止损"这套组合查干净。

第六十二轮出来两个真东西：stop_confirm=2（01 25.01→25.96、02 19.16→19.55，调仓还少了）
和 trail16+confirm2（01 26.52/−10.46，02 19.77/−6.45）。但两条都在"止损"这同一个维度上，
叠加就有过拟合嫌疑，必须过四关：
1. 曲线：confirm2 之上再扫 trail 12~20，看组合是不是孤点；
2. 抗压：成本×2/×3、滞后两天；
3. 分半：前后半段四个格子；
4. 逐年：收益从哪一年来、有没有牺牲某一年。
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

    print("==== 1. confirm2 之上的 trail 曲线 ====")
    for tp in (None, 0.12, 0.14, 0.16, 0.18, 0.20):
        over = dict(stop_confirm=2)
        if tp:
            over["trail_pct"] = tp
        for tag in ("01", "02"):
            s, t, _ = go(panel, tag, over)
            out["%s-c2-trail%s" % (tag, tp)] = dict(full=s, trades=t)
            show("%s confirm2 trail=%s" % (tag, tp), s, t)

    print("\n==== 2. 抗压（confirm2+trail16）====")
    for label, cost, lag in (("成本×2", COST * 2, 1), ("成本×3", COST * 3, 1), ("滞后两天", COST, 2)):
        for tag in ("01", "02"):
            s, t, _ = go(panel, tag, dict(stop_confirm=2, trail_pct=0.16), cost=cost, lag=lag)
            out["%s-%s" % (tag, label)] = dict(full=s, trades=t)
            show("%s c2t16 %s" % (tag, label), s, t)

    print("\n==== 3. 前后半段 ====")
    mid = panel.index[len(panel) // 2]
    for tag in ("01", "02"):
        for half, sl in (("前", panel.loc[:mid]), ("后", panel.loc[mid:])):
            for nm, over in (("基线", {}), ("c2t16", dict(stop_confirm=2, trail_pct=0.16))):
                core = S.core_ret(sl, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
                kw = S.sat_params(PARTS[tag][3])
                kw.update(over)
                r = bt.run2(sl, list(S.UNIVERSE), **kw)
                s = stats(blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], COST))
                out["%s-%s-%s" % (tag, half, nm)] = dict(full=s)
                show("%s %s半段 %s" % (tag, half, nm), s, r["trades"])

    print("\n==== 4. 逐年 ====")
    ys = {}
    for tag in ("01", "02"):
        for nm, over in (("base", {}), ("c2t16", dict(stop_confirm=2, trail_pct=0.16))):
            s, t, ret = go(panel, tag, over)
            ys["%s-%s" % (tag, nm)] = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
    for k, v in ys.items():
        print("%-10s %s" % (k, " ".join("%d:%+.1f%%" % (y, v[y] * 100) for y in v.index)))

    with open(os.path.join(BASE, "research_v63_legacy.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": out, "yearly": {k: {str(i): float(x) for i, x in v.items()}
                                             for k, v in ys.items()}}, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v63_legacy.json")


if __name__ == "__main__":
    main()
