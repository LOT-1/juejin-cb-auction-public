# coding=utf-8
"""第五十九轮：把移动止损这条线画完，再决定要不要写进现役。

第五十八轮 trail=15% 是唯一"两盘同向、收益升、回撤降"的一条：
01 25.01→25.23 / −11.18→−10.51 / 卡玛 2.24→2.40；02 19.16→19.28 / −6.50→−6.45。
但一个点好看不算数。本轮做三件事：
1. 画曲线：12/14/15/16/18/20/25%，看 15 是峰还是坡。
2. 查它跟现役止损线的关系：trail15 + stop_ma 30/50/关掉，看是不是在替代均线。
3. 抗压：成本 ×2/×3、滞后两天、前后半段、逐年，确认不是某一年撞上的。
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


def go(panel, tag, over, cw, prof, cost=COST, lag=1):
    core = S.core_ret(panel, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
    kw = S.sat_params(prof)
    kw.update(over)
    r = bt.run2(panel, list(S.UNIVERSE), cost=cost, lag=lag, **kw)
    s = stats(blend_multi([core, r["_ret"]], [cw, 1.0 - cw], cost))
    return s, r["trades"], r["_ret"]


def show(name, s, trades):
    calmar = s["cagr"] / abs(s["mdd"]) if s["mdd"] else float("nan")
    print("%-40s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  卡玛 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100, s["sharpe"], calmar, trades))


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    out = {}

    print("==== 1. 曲线 ====")
    for tp in (0.12, 0.14, 0.15, 0.16, 0.18, 0.20, 0.25):
        for tag in ("01", "02"):
            s, t, _ = go(panel, tag, dict(trail_pct=tp), PARTS[tag][2], PARTS[tag][3])
            out["%s-trail%.2f" % (tag, tp)] = dict(full=s, trades=t)
            show("%s trail=%.0f%%" % (tag, tp * 100), s, t)

    print("\n==== 2. 与均线止损的关系（trail 15%）====")
    for sm in (None, 30, 50, 40):
        for tag in ("01", "02"):
            s, t, _ = go(panel, tag, dict(trail_pct=0.15, stop_ma=sm), PARTS[tag][2], PARTS[tag][3])
            out["%s-trail15-stop%s" % (tag, sm)] = dict(full=s, trades=t)
            show("%s trail15 + stop_ma=%s" % (tag, sm), s, t)

    print("\n==== 3. 抗压（trail 15% 对现役基线）====")
    for label, over in (("成本×2", dict(trail_pct=0.15)), ("成本×3", dict(trail_pct=0.15))):
        mult = 2 if label.endswith("2") else 3
        for tag in ("01", "02"):
            s, t, _ = go(panel, tag, over, PARTS[tag][2], PARTS[tag][3], cost=COST * mult)
            out["%s-%s" % (tag, label)] = dict(full=s, trades=t)
            show("%s trail15 %s" % (tag, label), s, t)

    for tag in ("01", "02"):
        s, t, _ = go(panel, tag, dict(trail_pct=0.15), PARTS[tag][2], PARTS[tag][3], lag=2)
        out["%s-lag2" % tag] = dict(full=s, trades=t)
        show("%s trail15 滞后两天" % tag, s, t)

    mid = panel.index[len(panel) // 2]
    for tag in ("01", "02"):
        for half, sl in (("前", panel.loc[:mid]), ("后", panel.loc[mid:])):
            for tp in (None, 0.15):
                core = S.core_ret(sl, parts=PARTS[tag][0], risk_ma=PARTS[tag][1], gold_ma=S.GOLD_GATE_MA)
                kw = S.sat_params(PARTS[tag][3])
                if tp:
                    kw["trail_pct"] = tp
                r = bt.run2(sl, list(S.UNIVERSE), **kw)
                s = stats(blend_multi([core, r["_ret"]], [PARTS[tag][2], 1 - PARTS[tag][2]], COST))
                out["%s-%s-half-trail%s" % (tag, half, tp)] = dict(full=s)
                show("%s %s半段 trail=%s" % (tag, half, tp), s, r["trades"])

    print("\n==== 4. 逐年（trail 15% vs 基线）====")
    ys = {}
    for tag in ("01", "02"):
        for nm, over in (("base", {}), ("t15", dict(trail_pct=0.15))):
            s, t, ret = go(panel, tag, over, PARTS[tag][2], PARTS[tag][3])
            ys["%s-%s" % (tag, nm)] = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
    for k, v in ys.items():
        print("%-10s %s" % (k, " ".join("%d:%+.1f%%" % (y, v[y] * 100) for y in v.index)))

    with open(os.path.join(BASE, "research_v59.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": out, "yearly": {k: {str(i): float(x) for i, x in v.items()}
                                             for k, v in ys.items()}}, f, ensure_ascii=False, indent=1, default=str)
    print("\nOUT research_v59.json")


if __name__ == "__main__":
    main()
